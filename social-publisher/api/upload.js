import { issueSignedToken, put } from '@vercel/blob';
import { handleUpload, handleUploadPresigned } from '@vercel/blob/client';

const ALLOWED_MIME_TYPES = ['image/jpeg', 'image/png', 'image/webp'];
const ALLOWED_EXT_RE = /\.(jpe?g|png|webp)$/i;
const MAX_CLIENT_UPLOAD_BYTES = 20 * 1024 * 1024;
const MAX_SERVER_PROXY_BYTES = 4.5 * 1024 * 1024;

function sanitizePathname(filename = 'upload.jpg') {
  const base = String(filename || 'upload.jpg')
    .split(/[\\/]/)
    .pop()
    .replace(/[^a-zA-Z0-9._-]/g, '_');
  return `media/${Date.now()}-${base || 'image.jpg'}`;
}

function isAllowedImageName(pathname) {
  return ALLOWED_EXT_RE.test(String(pathname || '').trim());
}

export async function POST(request) {
  const hasRwToken = Boolean(process.env.BLOB_READ_WRITE_TOKEN);
  const hasOidc = Boolean(
    process.env.VERCEL_OIDC_TOKEN ||
      request.headers.get('x-vercel-oidc-token') ||
      process.env.BLOB_STORE_ID,
  );
  const webhookPublicKey = process.env.BLOB_WEBHOOK_PUBLIC_KEY || undefined;

  if (!hasRwToken && !hasOidc) {
    return Response.json(
      {
        error:
          'Vercel Blob is not configured. Connect your Blob store in Vercel Project Settings → Storage (sets BLOB_READ_WRITE_TOKEN or BLOB_STORE_ID + BLOB_WEBHOOK_PUBLIC_KEY).',
      },
      { status: 500 },
    );
  }

  const contentType = (request.headers.get('content-type') || '').toLowerCase();

  // Client-side direct upload flow (bypasses Vercel's ~4.5 MB serverless request body limit)
  if (contentType.includes('application/json')) {
    try {
      const body = await request.json();

      // If using OIDC without a static BLOB_READ_WRITE_TOKEN, use handleUploadPresigned + BLOB_WEBHOOK_PUBLIC_KEY
      if (!hasRwToken && hasOidc) {
        if (!webhookPublicKey) {
          return Response.json(
            {
              error:
                'BLOB_WEBHOOK_PUBLIC_KEY is not defined. Reconnect your Vercel Blob store or set BLOB_WEBHOOK_PUBLIC_KEY in Environment Variables.',
            },
            { status: 500 },
          );
        }
        const jsonResponse = await handleUploadPresigned({
          body,
          request,
          webhookPublicKey,
          getSignedToken: async (pathname) => {
            if (!isAllowedImageName(pathname)) {
              throw new Error('Only JPG, PNG, or WebP images are allowed.');
            }
            const token = await issueSignedToken({
              pathname: '*',
              operations: ['put'],
              validUntil: Date.now() + 5 * 60 * 1000,
              allowedContentTypes: ALLOWED_MIME_TYPES,
            });
            return {
              token,
              urlOptions: {
                access: 'public',
                allowedContentTypes: ALLOWED_MIME_TYPES,
                addRandomSuffix: true,
                maximumSizeInBytes: MAX_CLIENT_UPLOAD_BYTES,
              },
            };
          },
          onUploadCompleted: async () => {
            // URL is returned directly to the browser by @vercel/blob/client uploadPresigned().
          },
        });
        return Response.json(jsonResponse);
      }

      // Standard static-token client upload flow using BLOB_READ_WRITE_TOKEN
      const jsonResponse = await handleUpload({
        body,
        request,
        token: process.env.BLOB_READ_WRITE_TOKEN,
        onBeforeGenerateToken: async (pathname) => {
          if (!isAllowedImageName(pathname)) {
            throw new Error('Only JPG, PNG, or WebP images are allowed.');
          }
          return {
            allowedContentTypes: ALLOWED_MIME_TYPES,
            addRandomSuffix: true,
            maximumSizeInBytes: MAX_CLIENT_UPLOAD_BYTES,
          };
        },
        onUploadCompleted: async () => {
          // URL is returned directly to the browser by @vercel/blob/client upload().
        },
      });
      return Response.json(jsonResponse);
    } catch (error) {
      return Response.json(
        { error: error?.message || 'Failed to authorize Vercel Blob upload.' },
        { status: 400 },
      );
    }
  }

  // Fallback for direct multipart/form-data uploads (<= 4.5 MB)
  if (contentType.includes('multipart/form-data')) {
    try {
      const formData = await request.formData();
      const file = formData.get('image') || formData.get('file');
      if (!file || typeof file === 'string') {
        return Response.json({ error: 'Please select an image file to upload.' }, { status: 400 });
      }

      const mime = String(file.type || '').toLowerCase();
      if (!isAllowedImageName(file.name) || (mime && !ALLOWED_MIME_TYPES.includes(mime))) {
        return Response.json(
          { error: 'Only JPG, PNG, or WebP images are allowed.' },
          { status: 400 },
        );
      }

      if (file.size > MAX_SERVER_PROXY_BYTES) {
        return Response.json(
          {
            error:
              'File exceeds Vercel 4.5 MB serverless body limit for direct upload; use client-side Blob upload instead.',
          },
          { status: 413 },
        );
      }

      const blob = await put(sanitizePathname(file.name), file, {
        access: 'public',
        contentType: mime || undefined,
        addRandomSuffix: true,
      });

      return Response.json({
        file: blob.url,
        url: blob.url,
        originalName: file.name,
        size: file.size,
        mimetype: mime || blob.contentType,
      });
    } catch (error) {
      return Response.json(
        { error: error?.message || 'Upload to Vercel Blob failed.' },
        { status: 400 },
      );
    }
  }

  return Response.json(
    { error: 'Unsupported Content-Type. Send application/json (client upload) or multipart/form-data.' },
    { status: 415 },
  );
}
