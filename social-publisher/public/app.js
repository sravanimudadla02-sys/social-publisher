(() => {
  const $ = id => document.getElementById(id);

  const PLATFORMS = {
    instagram: {
      name: 'Instagram',
      handle: '@yourbrand',
      defaultUrl: 'https://www.instagram.com/',
      hint: 'Image required · max 2,200 chars · 30 #tags',
      maxChars: 2200,
      maxHashtags: 30,
      requiresImage: true,
      iconClass: 'icon-instagram',
      svg: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="2" width="20" height="20" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1"/></svg>'
    },
    facebook: {
      name: 'Facebook',
      handle: 'Your Brand Page',
      defaultUrl: 'https://www.facebook.com/',
      hint: 'Page post · text, links & photo',
      maxChars: 63206,
      requiresImage: false,
      iconClass: 'icon-facebook',
      svg: '<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><path d="M14 13.5h2.5l1-4H14v-2c0-1.03 0-2 2-2h1.5V2.14c-.326-.043-1.557-.14-2.857-.14C11.928 2 10 3.657 10 6.7v2.8H7v4h3V22h4v-8.5z"/></svg>'
    },
    gmb: {
      name: 'Google Business Profile',
      handle: 'Your Storefront · Google',
      defaultUrl: 'https://business.google.com/',
      hint: 'Local post + CTA · max 1,500 chars',
      maxChars: 1500,
      requiresImage: false,
      iconClass: 'icon-gmb',
      svg: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 9l2-5h14l2 5"/><path d="M3 9a3 3 0 0 0 6 0 3 3 0 0 0 6 0 3 3 0 0 0 6 0"/><path d="M5 12v8h14v-8"/></svg>'
    },
    linkedin: {
      name: 'LinkedIn',
      handle: 'Your Company · LinkedIn',
      defaultUrl: 'https://www.linkedin.com/feed/',
      hint: 'Professional feed · max 3,000 chars',
      maxChars: 3000,
      requiresImage: false,
      iconClass: 'icon-linkedin',
      svg: '<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><path d="M6.94 5a2 2 0 1 1-4-.002 2 2 0 0 1 4 .002zM7 8.48H3V21h4V8.48zm6.32 0H9.34V21h3.94v-6.57c0-3.66 4.77-4 4.77 0V21H22v-7.93c0-6.17-7.06-5.94-8.72-2.91l.04-1.68z"/></svg>'
    }
  };

  const EMOJI_CATEGORIES = {
    'Festivals & Party': ['🎉', '🪔', '✨', '🎊', '🎂', '🎁', '🥳', '🥂', '🎆', '🎇', '🕯️', '🌟', '🎄', '🌙', '💐', '🎈'],
    'Promo & Shop': ['🔥', '📣', '🛍️', '💸', '🏷️', '⚡', '🚀', '💎', '🛒', '📦', '✅', '👉', '⏰', '💯', '🏆', '🆕'],
    'Warmth & Smileys': ['😊', '🙏', '❤️', '🧡', '💛', '💚', '💙', '🤝', '👏', '🙌', '🤩', '😍', '🌞', '🌈', '☕', '🌻']
  };

  const HASHTAG_PACKS = {
    Promotional: ['#FlashSale', '#LimitedOffer', '#ShopNow', '#ExclusiveDeal', '#SaveBig'],
    Festival: ['#FestivalWishes', '#SeasonGreetings', '#Celebration', '#JoyAndPeace', '#FestiveVibes'],
    Announcement: ['#Announcement', '#BigNews', '#NowLive', '#NewLaunch', '#StayTuned'],
    Engagement: ['#SmallBusiness', '#Community', '#CustomerLove', '#BehindTheScenes']
  };

  const CTA_LABELS = {
    LEARN_MORE: 'Learn more',
    SHOP: 'Shop',
    ORDER: 'Order online',
    BOOK: 'Book',
    SIGN_UP: 'Sign up'
  };

  const state = {
    category: 'promotional',
    editingDraftId: null,
    templates: [],
    selectedPlatforms: ['instagram', 'facebook', 'gmb', 'linkedin'],
    activePreviewTab: 'all',
    image: null,
    imageOriginalName: null,
    imageUrl: null,
    isUploading: false,
    config: { mode: 'sandbox', publicBaseUrl: '', isVercel: false, blobUploadEnabled: false, blobUploadMode: 'none', platforms: {}, fields: {} },
    simulateFailures: new Set(),
    activeEmojiTab: Object.keys(EMOJI_CATEGORIES)[0],
    lastPublishPost: null,
    historyPosts: []
  };

  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));

  const quill = new Quill('#editor', {
    theme: 'snow',
    placeholder: 'Write your promotional offer, festival wish, or announcement… Use #hashtags, emojis, and links.',
    modules: {
      toolbar: [
        [{ header: [1, 2, false] }],
        ['bold', 'italic', 'underline', 'strike'],
        [{ list: 'ordered' }, { list: 'bullet' }],
        ['blockquote', 'link', 'clean']
      ]
    }
  });

  function getPlainText() {
    return quill.getText().replace(/\n$/, '').trim();
  }

  function extractHashtags(text) {
    const matches = text.match(/(^|[\s(])(#[a-zA-Z0-9_\u00C0-\u024F\u0900-\u097F]+)/g) || [];
    const set = new Set();
    matches.forEach(m => set.add(m.trim().replace(/^[(\s]+/, '')));
    return [...set];
  }

  function insertAtCursor(str) {
    quill.focus();
    const range = quill.getSelection(true) || { index: quill.getLength() - 1, length: 0 };
    quill.insertText(range.index, str);
    quill.setSelection(range.index + str.length);
  }

  function showError(msg) {
    const el = $('composer-error');
    if (!msg) {
      el.classList.add('hide');
      el.textContent = '';
      return;
    }
    el.textContent = msg;
    el.classList.remove('hide');
  }

  function formatBytes(bytes) {
    if (!bytes) return '';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  function getAccountInfo(key) {
    const fallback = PLATFORMS[key];
    const remote = state.config?.platforms?.[key];
    return {
      accountName: remote?.accountName || fallback.handle,
      accountUrl: remote?.accountUrl || fallback.defaultUrl
    };
  }

  function updateDeliveryModeBar() {
    const isLive = state.config?.mode === 'live';
    const sbBtn = $('quick-mode-sandbox');
    const liveBtn = $('quick-mode-live');
    const noteEl = $('delivery-mode-note');
    if (sbBtn && liveBtn) {
      sbBtn.classList.toggle('active', !isLive);
      liveBtn.classList.toggle('active', isLive);
    }
    if (noteEl) {
      if (isLive) {
        const selected = state.selectedPlatforms;
        const readyCount = selected.filter(k => state.config?.platforms?.[k]?.configured).length;
        const needsCount = selected.length - readyCount;
        noteEl.textContent = needsCount > 0
          ? `Live API active — ${readyCount} of ${selected.length} selected ready (${needsCount} need credentials).`
          : `Live API active — ready to post picture & text directly to ${readyCount} selected account(s).`;
      } else {
        noteEl.textContent = 'Sandbox mode — simulates delivery, copies caption, and opens your account profiles.';
      }
    }
  }

  // Render Platforms
  function renderPlatforms() {
    const textLen = getPlainText().length;
    const isLive = state.config?.mode === 'live';
    updateDeliveryModeBar();
    $('platform-list').innerHTML = Object.entries(PLATFORMS).map(([key, p]) => {
      const checked = state.selectedPlatforms.includes(key);
      const over = textLen > p.maxChars;
      const missingImg = key === 'instagram' && checked && !state.image;
      const acct = getAccountInfo(key);
      const pCfg = state.config?.platforms?.[key] || {};
      const statusPill = pCfg.configured
        ? `<span class="badge success" style="font-size:0.68rem">${isLive ? 'Live Ready' : 'API Linked'}</span>`
        : isLive
          ? '<span class="badge warn" style="font-size:0.68rem">Setup Needed</span>'
          : '<span class="badge pending" style="font-size:0.68rem">Profile Link</span>';
      const cfgBtnLabel = isLive && !pCfg.configured ? 'Connect API' : 'Set account';
      return `
        <label class="platform-card ${checked ? 'selected' : ''}">
          <input type="checkbox" value="${key}" ${checked ? 'checked' : ''}>
          <div class="platform-icon ${p.iconClass}">${p.svg}</div>
          <div class="platform-body">
            <div class="platform-title">
              <span>${p.name}</span>
              ${statusPill}
            </div>
            <div class="platform-hint">${p.hint}</div>
            <div class="platform-meter ${over || missingImg ? 'over' : ''}">
              ${textLen.toLocaleString()} / ${p.maxChars.toLocaleString()} chars${missingImg ? ' · Image needed' : ''}
            </div>
            <div class="platform-account-row">
              <span class="plat-account-name" title="${esc(acct.accountName)}">${esc(acct.accountName)}</span>
              <div class="plat-actions">
                <a class="plat-link" href="${esc(acct.accountUrl)}" target="_blank" rel="noopener" title="Open ${esc(p.name)} account">Open ↗</a>
                <button type="button" class="plat-cfg-btn" data-cfg-platform="${key}">${cfgBtnLabel}</button>
              </div>
            </div>
          </div>
        </label>
      `;
    }).join('');

    $('platform-list').querySelectorAll('input[type="checkbox"]').forEach(cb => {
      cb.onchange = () => {
        if (cb.checked) {
          if (!state.selectedPlatforms.includes(cb.value)) state.selectedPlatforms.push(cb.value);
        } else {
          state.selectedPlatforms = state.selectedPlatforms.filter(x => x !== cb.value);
        }
        if (state.activePreviewTab !== 'all' && !state.selectedPlatforms.includes(state.activePreviewTab)) {
          state.activePreviewTab = 'all';
        }
        renderPlatforms();
        renderPreviews();
      };
    });

    $('platform-list').querySelectorAll('.plat-link').forEach(link => {
      link.onclick = e => e.stopPropagation();
    });

    $('platform-list').querySelectorAll('.plat-cfg-btn').forEach(btn => {
      btn.onclick = e => {
        e.preventDefault();
        e.stopPropagation();
        openConfigModal(btn.dataset.cfgPlatform);
      };
    });
  }

  // Render Emoji Drawer
  function renderEmojis() {
    $('emoji-tabs').innerHTML = Object.keys(EMOJI_CATEGORIES).map(cat => `
      <button type="button" class="drawer-tab ${state.activeEmojiTab === cat ? 'active' : ''}" data-ecat="${cat}">${cat}</button>
    `).join('');

    $('emoji-tabs').querySelectorAll('button').forEach(btn => {
      btn.onclick = () => {
        state.activeEmojiTab = btn.dataset.ecat;
        renderEmojis();
      };
    });

    $('emoji-grid').innerHTML = EMOJI_CATEGORIES[state.activeEmojiTab].map(emoji => `
      <button type="button" class="emoji-btn" title="Insert ${emoji}">${emoji}</button>
    `).join('');

    $('emoji-grid').querySelectorAll('button').forEach(btn => {
      btn.onclick = () => insertAtCursor(btn.textContent);
    });
  }

  // Render Hashtag Packs
  function renderHashtagPacks() {
    $('hashtag-packs').innerHTML = Object.entries(HASHTAG_PACKS).map(([group, tags]) => `
      <div class="pack-row">
        <span class="pack-label">${group}</span>
        ${tags.map(t => `<button type="button" class="tag-btn" data-tag="${t}">${t}</button>`).join('')}
      </div>
    `).join('');

    $('hashtag-packs').querySelectorAll('button').forEach(btn => {
      btn.onclick = () => {
        const current = getPlainText();
        const prefix = current && !current.endsWith(' ') && !current.endsWith('\n') ? ' ' : '';
        insertAtCursor(`${prefix}${btn.dataset.tag} `);
      };
    });
  }

  function addCustomHashtag() {
    const input = $('custom-hashtag-input');
    const cleaned = input.value.trim().replace(/^#+/, '').replace(/\s+/g, '');
    if (!cleaned) return;
    const current = getPlainText();
    const prefix = current && !current.endsWith(' ') && !current.endsWith('\n') ? ' ' : '';
    insertAtCursor(`${prefix}#${cleaned} `);
    input.value = '';
  }

  // Live metrics & preview updates
  function updateMetrics() {
    const text = getPlainText();
    const tags = extractHashtags(text);
    $('char-count').textContent = `${text.length.toLocaleString()} chars`;
    $('hashtag-count').textContent = `${tags.length} hashtag${tags.length === 1 ? '' : 's'}`;
    $('hashtag-count').classList.toggle('warn', tags.length > 30);

    const metaBox = $('detected-meta');
    if (tags.length) {
      $('detected-hashtags').innerHTML = tags.map(t => `<span class="meta-pill">${esc(t)}</span>`).join('');
      metaBox.classList.remove('hide');
    } else {
      metaBox.classList.add('hide');
    }

    renderPlatforms();
    renderPreviews();
  }

  function formatPreviewText(text) {
    const tokenRe = /(https?:\/\/[^\s)<>"]+)|((?:^|\s)#[a-zA-Z0-9_\u00C0-\u024F\u0900-\u097F]+)/g;
    let out = '';
    let last = 0;
    for (const match of text.matchAll(tokenRe)) {
      const idx = match.index;
      if (idx > last) out += esc(text.slice(last, idx));
      if (match[1]) {
        out += `<span class="mock-link">${esc(match[1])}</span>`;
      } else if (match[2]) {
        const leadingSpace = match[2].match(/^\s*/)[0];
        const tag = match[2].slice(leadingSpace.length);
        out += `${esc(leadingSpace)}<span class="mock-tag">${esc(tag)}</span>`;
      }
      last = idx + match[0].length;
    }
    if (last < text.length) out += esc(text.slice(last));
    return out;
  }

  function validatePlatformClient(key, text) {
    const p = PLATFORMS[key];
    const warns = [];
    if (!text && !state.image) warns.push('Post content cannot be empty.');
    if (text.length > p.maxChars) warns.push(`Exceeds ${p.maxChars.toLocaleString()} character limit (${text.length.toLocaleString()}).`);
    if (key === 'instagram' && !state.image) warns.push('Instagram requires an image attachment.');
    if (key === 'instagram') {
      const tags = extractHashtags(text);
      if (tags.length > 30) warns.push(`Instagram allows max 30 hashtags (${tags.length} used).`);
    }
    const ctaUrl = $('cta-url').value.trim();
    if (key === 'gmb' && ctaUrl && !/^https?:\/\//i.test(ctaUrl)) {
      warns.push('GMB CTA URL should start with http:// or https://');
    }
    return warns;
  }

  function buildMockCard(key, text) {
    const p = PLATFORMS[key];
    const warns = validatePlatformClient(key, text);
    const ctaType = $('cta-type').value;
    const ctaUrl = $('cta-url').value.trim();

    const footers = {
      instagram: '<span>♡ Like</span><span>💬 Comment</span><span>↗ Share</span><span>🔖 Save</span>',
      facebook: '<span>👍 Like</span><span>💬 Comment</span><span>↗ Share</span>',
      gmb: '<span>📍 View on Google</span><span>↗ Share</span>',
      linkedin: '<span>👍 Like</span><span>💬 Comment</span><span>🔁 Repost</span><span>➤ Send</span>'
    };

    const mediaBlock = state.imageUrl
      ? `<div class="mock-media"><img src="${esc(state.imageUrl)}" alt="Post preview"></div>`
      : '';

    const ctaBlock = key === 'gmb' && ctaType && ctaUrl
      ? `<div class="mock-cta"><a class="mock-cta-btn" href="${esc(ctaUrl)}" target="_blank" rel="noopener">${esc(CTA_LABELS[ctaType] || 'Learn more')}</a></div>`
      : '';

    const bodyText = text
      ? `<div class="mock-body">${formatPreviewText(text)}</div>`
      : `<div class="mock-body" style="color:var(--ink-light);font-style:italic">No caption text yet…</div>`;

    const acct = getAccountInfo(key);
    return `
      <div class="mock-card">
        <div class="mock-head">
          <div class="platform-icon ${p.iconClass}">${p.svg}</div>
          <div>
            <div class="mock-author">${p.name}</div>
            <div class="mock-sub">${esc(acct.accountName)} · Preview</div>
          </div>
        </div>
        ${key === 'instagram' ? mediaBlock + bodyText : bodyText + mediaBlock}
        ${ctaBlock}
        <div class="mock-foot">${footers[key]}</div>
        ${warns.map(w => `<div class="mock-warn">⚠ ${esc(w)}</div>`).join('')}
      </div>
    `;
  }

  function renderPreviews() {
    const selected = state.selectedPlatforms;
    const tabsEl = $('preview-tabs');
    const stageEl = $('preview-stage');

    if (!selected.length) {
      tabsEl.innerHTML = '';
      stageEl.innerHTML = '<div class="empty-state"><p>Select at least one platform to see live previews.</p></div>';
      return;
    }

    const tabs = [['all', `All (${selected.length})`], ...selected.map(k => [k, PLATFORMS[k].name])];
    tabsEl.innerHTML = tabs.map(([k, label]) => `
      <button type="button" class="pv-tab ${state.activePreviewTab === k ? 'active' : ''}" data-pv="${k}">${label}</button>
    `).join('');

    tabsEl.querySelectorAll('button').forEach(btn => {
      btn.onclick = () => {
        state.activePreviewTab = btn.dataset.pv;
        renderPreviews();
      };
    });

    const text = getPlainText();
    if (!text && !state.image) {
      stageEl.innerHTML = '<div class="empty-state"><p>Write your post or upload an image to preview how it renders on each selected platform.</p></div>';
      return;
    }

    const listToShow = state.activePreviewTab === 'all' ? selected : [state.activePreviewTab];
    stageEl.innerHTML = listToShow.map(k => buildMockCard(k, text)).join('');
  }

  // Image Upload (Vercel Blob client-side upload on Vercel + XHR progress fallback locally)
  const ALLOWED_IMAGE_MIME = new Set(['image/jpeg', 'image/jpg', 'image/png', 'image/webp']);
  const ALLOWED_IMAGE_EXT_RE = /\.(jpe?g|png|webp)$/i;
  const MAX_VERCEL_BLOB_BYTES = 20 * 1024 * 1024;
  const MAX_SERVER_PROXY_BYTES = 4.5 * 1024 * 1024;
  let blobClientLoader = null;

  function resolveMediaUrl(imageRef) {
    if (!imageRef) return null;
    if (/^https?:\/\//i.test(imageRef) || imageRef.startsWith('/uploads/')) return imageRef;
    return `/uploads/${imageRef}`;
  }

  function loadVercelBlobClient() {
    if (!blobClientLoader) {
      blobClientLoader = import('https://esm.sh/@vercel/blob@2/client').catch(err => {
        blobClientLoader = null;
        throw err;
      });
    }
    return blobClientLoader;
  }

  function setUploadError(msg) {
    const el = $('upload-error-inline');
    const dz = $('dropzone');
    if (msg) {
      el.textContent = msg;
      el.classList.remove('hide');
      dz.classList.add('has-error');
    } else {
      el.textContent = '';
      el.classList.add('hide');
      dz.classList.remove('has-error');
    }
  }

  function setUploadProgress(active, pct = 0, label = 'Uploading image…') {
    const wrap = $('upload-progress-wrap');
    const dz = $('dropzone');
    if (active) {
      const clamped = Math.max(0, Math.min(100, Math.round(pct)));
      $('upload-progress-label').textContent = label;
      $('upload-progress-pct').textContent = `${clamped}%`;
      $('upload-progress-fill').style.width = `${clamped}%`;
      wrap.classList.remove('hide');
      dz.classList.add('is-uploading');
    } else {
      wrap.classList.add('hide');
      dz.classList.remove('is-uploading');
    }
  }

  function uploadViaFormDataWithProgress(file, onProgress) {
    return new Promise((resolve, reject) => {
      const fd = new FormData();
      fd.append('image', file);
      const xhr = new XMLHttpRequest();
      xhr.open('POST', '/api/upload');
      xhr.upload.onprogress = evt => {
        if (evt.lengthComputable && onProgress) {
          onProgress((evt.loaded / evt.total) * 100);
        }
      };
      xhr.onload = () => {
        let data = {};
        try {
          data = JSON.parse(xhr.responseText || '{}');
        } catch {
          data = {};
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(data);
        } else {
          reject(new Error(data.error || `Upload failed (HTTP ${xhr.status}).`));
        }
      };
      xhr.onerror = () => reject(new Error('Network error while uploading image.'));
      xhr.send(fd);
    });
  }

  async function uploadImageFile(file) {
    if (!file) return;
    showError('');
    setUploadError('');

    const mime = String(file.type || '').toLowerCase();
    if (!ALLOWED_IMAGE_EXT_RE.test(file.name) || (mime && !ALLOWED_IMAGE_MIME.has(mime))) {
      const msg = 'Only JPG, PNG, or WebP images are supported.';
      setUploadError(msg);
      return showError(msg);
    }

    const useBlobClient = Boolean(state.config?.isVercel);
    const maxBytes = (useBlobClient || state.config?.blobUploadEnabled) ? MAX_VERCEL_BLOB_BYTES : 8 * 1024 * 1024;
    if (file.size > maxBytes) {
      const msg = `Image is ${formatBytes(file.size)}; maximum allowed is ${formatBytes(maxBytes)}.`;
      setUploadError(msg);
      return showError(msg);
    }

    state.isUploading = true;
    $('publish-btn').disabled = true;
    $('save-draft-btn').disabled = true;
    setUploadProgress(true, 5, useBlobClient ? 'Authorizing public storage upload…' : 'Uploading image…');

    try {
      let resultData = null;

      if (useBlobClient) {
        try {
          const { upload, uploadPresigned } = await loadVercelBlobClient();
          const safeName = file.name.replace(/[^a-zA-Z0-9._-]/g, '_') || 'image.jpg';
          const uploader = state.config?.blobUploadMode === 'presigned' && typeof uploadPresigned === 'function'
            ? uploadPresigned
            : upload;
          const blob = await uploader(`media/${Date.now()}-${safeName}`, file, {
            access: 'public',
            handleUploadUrl: '/api/upload',
            onUploadProgress: evt => {
              const pct = typeof evt?.percentage === 'number' ? evt.percentage : 50;
              setUploadProgress(true, pct, 'Uploading to Vercel Blob…');
            }
          });
          if (!blob?.url || !/^https?:\/\//i.test(blob.url)) {
            throw new Error('Vercel Blob did not return a public HTTPS URL.');
          }
          resultData = {
            file: blob.url,
            url: blob.url,
            originalName: file.name,
            size: file.size
          };
        } catch (blobErr) {
          // If the CDN client SDK couldn't load and file fits serverless limit, try direct /api/upload fallback
          if (file.size <= MAX_SERVER_PROXY_BYTES && String(blobErr?.message || '').toLowerCase().includes('fetch')) {
            setUploadProgress(true, 20, 'Uploading via server to Vercel Blob…');
            resultData = await uploadViaFormDataWithProgress(file, pct => {
              setUploadProgress(true, pct, 'Uploading to Vercel Blob…');
            });
          } else {
            throw blobErr;
          }
        }
      } else {
        resultData = await uploadViaFormDataWithProgress(file, pct => {
          setUploadProgress(true, pct, 'Uploading image…');
        });
      }

      const resolvedUrl = resolveMediaUrl(resultData.url || resultData.file);
      state.image = resultData.file || resolvedUrl;
      state.imageOriginalName = resultData.originalName || file.name;
      state.imageUrl = resolvedUrl;
      $('thumb-img').src = resolvedUrl;
      $('thumb-name').textContent = state.imageOriginalName;
      $('thumb-meta').textContent = `${formatBytes(resultData.size || file.size)} · ${/^https:\/\//i.test(resolvedUrl) ? 'Public HTTPS URL ready' : 'Ready to publish'}`;
      $('dropzone-empty').classList.add('hide');
      $('dropzone-preview').classList.remove('hide');
      renderPlatforms();
      renderPreviews();
    } catch (err) {
      const msg = err?.message || 'Image upload failed.';
      setUploadError(msg);
      showError(msg);
    } finally {
      state.isUploading = false;
      $('publish-btn').disabled = false;
      $('save-draft-btn').disabled = false;
      setUploadProgress(false);
    }
  }

  function clearImage() {
    state.image = null;
    state.imageOriginalName = null;
    state.imageUrl = null;
    $('file-input').value = '';
    setUploadError('');
    setUploadProgress(false);
    $('dropzone-preview').classList.add('hide');
    $('dropzone-empty').classList.remove('hide');
    renderPlatforms();
    renderPreviews();
  }

  // Status Rendering & Retry
  function statusBadge(status) {
    const label = status === 'success' ? 'Success' : status === 'failed' ? 'Failed' : 'Publishing…';
    return `<span class="badge ${status}">${label}</span>`;
  }

  function openPublishedUrls(results, copiedCaption = false) {
    const succeeded = results.filter(r => r.status === 'success');
    let blocked = 0;
    succeeded.forEach(r => {
      const targetUrl = r.url || getAccountInfo(r.platform).accountUrl;
      const win = window.open(targetUrl, '_blank', 'noopener');
      if (!win) blocked += 1;
    });
    const notice = $('status-notice');
    if (blocked > 0) {
      notice.textContent = `${copiedCaption ? 'Caption copied to clipboard, but your ' : 'Your '}browser blocked ${blocked} popup tab(s). Click "Open Accounts ↗" or each platform button below.`;
      notice.classList.remove('hide');
    } else if (copiedCaption) {
      notice.textContent = 'Caption copied to clipboard — paste it into the opened account page to post your photo.';
      notice.classList.remove('hide');
    } else {
      notice.classList.add('hide');
    }
  }

  function renderSandboxShareKit(post) {
    const kit = $('sandbox-share-kit');
    if (!kit) return;
    if (state.config?.mode === 'live' || post?.post_status === 'draft') {
      kit.classList.add('hide');
      kit.innerHTML = '';
      return;
    }

    const mediaUrl = resolveMediaUrl(post?.imageUrl || post?.image);
    const caption = post?.text || '';
    const isHttpMedia = Boolean(mediaUrl && /^https?:\/\//i.test(mediaUrl));

    kit.classList.remove('hide');
    kit.innerHTML = `
      <div class="sandbox-share-head">
        <span class="sandbox-share-title">Profile + Sandbox Share Kit</span>
        <span class="badge pending">Simulated</span>
      </div>
      <div class="sandbox-share-media">
        ${mediaUrl ? `<img class="sandbox-share-thumb" src="${esc(mediaUrl)}" alt="Post media">` : ''}
        <div class="sandbox-share-sub">
          ${caption ? esc(caption.slice(0, 95)) + (caption.length > 95 ? '…' : '') : 'Image-only post ready to share to your connected profiles.'}
        </div>
      </div>
      <div class="sandbox-share-actions">
        ${caption ? '<button type="button" id="sb-copy-caption-btn" class="btn btn-secondary btn-sm">Copy Caption</button>' : ''}
        ${mediaUrl ? `<button type="button" id="sb-download-img-btn" class="btn btn-secondary btn-sm">Download Image</button>` : ''}
        ${isHttpMedia ? '<button type="button" id="sb-copy-img-btn" class="btn btn-secondary btn-sm">Copy Image URL</button>' : ''}
      </div>
    `;

    const flashBtn = (btn, doneLabel) => {
      if (!btn) return;
      const orig = btn.textContent;
      btn.textContent = doneLabel;
      setTimeout(() => { btn.textContent = orig; }, 1600);
    };

    const copyCapBtn = $('sb-copy-caption-btn');
    if (copyCapBtn) {
      copyCapBtn.onclick = async () => {
        if (!navigator.clipboard?.writeText) return;
        await navigator.clipboard.writeText(caption);
        flashBtn(copyCapBtn, 'Copied!');
      };
    }

    const copyImgBtn = $('sb-copy-img-btn');
    if (copyImgBtn) {
      copyImgBtn.onclick = async () => {
        if (!navigator.clipboard?.writeText) return;
        await navigator.clipboard.writeText(mediaUrl);
        flashBtn(copyImgBtn, 'URL Copied!');
      };
    }

    const dlBtn = $('sb-download-img-btn');
    if (dlBtn && mediaUrl) {
      dlBtn.onclick = async () => {
        try {
          const resp = await fetch(mediaUrl);
          const blob = await resp.blob();
          const objUrl = URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = objUrl;
          a.download = post?.image_original_name || 'social-post.jpg';
          document.body.appendChild(a);
          a.click();
          a.remove();
          URL.revokeObjectURL(objUrl);
          flashBtn(dlBtn, 'Downloaded!');
        } catch {
          window.open(mediaUrl, '_blank', 'noopener');
        }
      };
    }
  }

  function renderPublishStatus(post) {
    state.lastPublishPost = post;
    const card = $('status-card');
    const list = $('status-list');
    card.classList.remove('hide');

    renderSandboxShareKit(post);

    const hasFailures = post.results.some(r => r.status === 'failed');
    const succeeded = post.results.filter(r => r.status === 'success');
    $('retry-all-btn').classList.toggle('hide', !hasFailures);
    $('open-all-accounts-btn').classList.toggle('hide', succeeded.length === 0);

    $('status-subtitle').textContent = `${succeeded.length} of ${post.results.length} platform(s) succeeded`;

    list.innerHTML = post.results.map(r => {
      const p = PLATFORMS[r.platform];
      const acct = getAccountInfo(r.platform);
      const postUrl = r.url || acct.accountUrl;
      const showSeparateAcct = r.status === 'success' && postUrl !== acct.accountUrl;
      return `
        <div class="status-item">
          <div class="status-row">
            <div class="status-left">
              <div class="platform-icon ${p.iconClass}" style="width:24px;height:24px;border-radius:6px">${p.svg}</div>
              <span>${p.name}</span>
            </div>
            ${statusBadge(r.status)}
          </div>
          ${r.status === 'success' ? `
            <div class="status-detail">Account: <strong>${esc(acct.accountName)}</strong> · ID: <code>${esc(r.external_id || 'published')}</code></div>
            <div class="status-actions">
              <a href="${esc(postUrl)}" target="_blank" rel="noopener" class="btn btn-primary btn-sm">Open in ${p.name} ↗</a>
              ${showSeparateAcct ? `<a href="${esc(acct.accountUrl)}" target="_blank" rel="noopener" class="btn btn-secondary btn-sm">Open Account ↗</a>` : ''}
            </div>
          ` : r.status === 'failed' ? `
            <div class="status-detail err">${esc(r.error)}</div>
            <div class="status-actions">
              <button type="button" class="btn btn-secondary btn-sm retry-one-btn" data-id="${post.id}" data-platform="${r.platform}">Retry ${p.name}</button>
              <a href="${esc(acct.accountUrl)}" target="_blank" rel="noopener" class="btn btn-ghost btn-sm">Open Account ↗</a>
            </div>
          ` : `
            <div class="status-detail">Sending request to ${p.name} (${esc(acct.accountName)})…</div>
          `}
        </div>
      `;
    }).join('');

    list.querySelectorAll('.retry-one-btn').forEach(btn => {
      btn.onclick = () => retryPost(Number(btn.dataset.id), btn.dataset.platform);
    });
  }

  async function retryPost(postId, platform = null) {
    try {
      const res = await fetch(`/api/posts/${postId}/retry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(platform ? { platform } : {})
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Retry failed.');
      if (state.lastPublishPost && state.lastPublishPost.id === postId) {
        renderPublishStatus(data);
      }
      await loadHistory();
    } catch (err) {
      showError(err.message);
    }
  }

  // Publish Action
  async function publishPost() {
    showError('');
    if (state.isUploading) {
      return showError('Please wait for the image upload to finish before publishing.');
    }
    const text = getPlainText();
    const platforms = [...state.selectedPlatforms];
    if (!platforms.length) {
      return showError('Please select at least one social media platform.');
    }
    if (!text && !state.image) {
      return showError('Please write a message or attach an image before publishing.');
    }

    $('publish-btn').disabled = true;
    $('publish-btn').textContent = 'Publishing…';

    // Show immediate pending status cards
    $('status-card').classList.remove('hide');
    $('status-notice').classList.add('hide');
    if ($('sandbox-share-kit')) $('sandbox-share-kit').classList.add('hide');
    $('open-all-accounts-btn').classList.add('hide');
    $('retry-all-btn').classList.add('hide');
    $('status-subtitle').textContent = `Publishing to ${platforms.length} platform(s)…`;
    $('status-list').innerHTML = platforms.map(k => `
      <div class="status-item">
        <div class="status-row">
          <div class="status-left">
            <div class="platform-icon ${PLATFORMS[k].iconClass}" style="width:24px;height:24px;border-radius:6px">${PLATFORMS[k].svg}</div>
            <span>${PLATFORMS[k].name}</span>
          </div>
          ${statusBadge('pending')}
        </div>
        <div class="status-detail">Dispatching via API…</div>
      </div>
    `).join('');

    try {
      const payload = {
        draftId: state.editingDraftId,
        html: quill.root.innerHTML,
        category: state.category,
        image: state.imageUrl || state.image,
        imageUrl: state.imageUrl,
        imageOriginalName: state.imageOriginalName,
        ctaType: $('cta-type').value || null,
        ctaUrl: $('cta-url').value.trim() || null,
        platforms,
        simulateFailures: [...state.simulateFailures]
      };
      const res = await fetch('/api/publish', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Publishing failed.');
      state.editingDraftId = null;
      renderPublishStatus(data);
      let copied = false;
      if (state.config?.mode !== 'live' && text && navigator.clipboard?.writeText) {
        try {
          await navigator.clipboard.writeText(text);
          copied = true;
        } catch {
          // Clipboard permission optional
        }
      }
      if ($('auto-open-accounts')?.checked) {
        openPublishedUrls(data.results || [], copied);
      } else if (copied) {
        const notice = $('status-notice');
        notice.textContent = 'Caption copied to clipboard — click Open in Platform ↗ below to paste and post.';
        notice.classList.remove('hide');
      }
      await Promise.all([loadHistory(), loadHealth()]);
    } catch (err) {
      showError(err.message);
    } finally {
      $('publish-btn').disabled = false;
      $('publish-btn').textContent = 'Submit & Publish';
    }
  }

  // History Loading & Actions
  async function loadHistory() {
    const params = new URLSearchParams();
    const postStatus = $('filter-post-status').value;
    const q = $('history-search').value.trim();
    const cat = $('filter-category').value;
    const plat = $('filter-platform').value;
    const status = $('filter-status').value;
    params.set('postStatus', postStatus);
    if (q) params.set('q', q);
    if (cat) params.set('category', cat);
    if (plat) params.set('platform', plat);
    if (status) params.set('status', status);

    const res = await fetch(`/api/posts?${params.toString()}`);
    const posts = await res.json();
    state.historyPosts = posts;

    // Update topbar count from published total when unfiltered
    if (postStatus === 'published' && !q && !cat && !plat && !status) {
      $('history-count-pill').textContent = posts.length;
    }

    const totalSuccess = posts.reduce((acc, p) => acc + p.results.filter(r => r.status === 'success').length, 0);
    const totalFailed = posts.reduce((acc, p) => acc + p.results.filter(r => r.status === 'failed').length, 0);
    $('stat-total').textContent = posts.length;
    $('stat-success').textContent = totalSuccess;
    $('stat-failed').textContent = totalFailed;

    const listEl = $('history-list');
    if (!posts.length) {
      listEl.innerHTML = '<div class="empty-state"><p>No posts or drafts match your filters yet.</p></div>';
      return;
    }

    listEl.innerHTML = posts.map(post => {
      const dateStr = new Date(post.created_at.replace(' ', 'T') + 'Z').toLocaleString();
      const isDraft = post.post_status === 'draft';
      const hasFailed = post.results.some(r => r.status === 'failed');
      return `
        <div class="history-item">
          <div>
            <div class="history-meta">
              <span class="badge cat">${esc(post.category || 'general')}</span>
              ${isDraft ? '<span class="badge pending">Draft</span>' : ''}
              <span>${esc(dateStr)}</span>
              ${post.hashtags?.length ? `<span>· ${post.hashtags.length} #tags</span>` : ''}
            </div>
            <div class="history-content">
              ${post.image ? `<img class="history-thumb" src="${esc(resolveMediaUrl(post.imageUrl || post.image))}" alt="Post image">` : ''}
              <p class="history-text">${esc(post.text.slice(0, 260))}${post.text.length > 260 ? '…' : ''}</p>
            </div>
            <div class="history-actions">
              <button type="button" class="btn btn-secondary btn-sm reuse-btn" data-id="${post.id}">${isDraft ? 'Edit Draft' : 'Reuse in Editor'}</button>
              ${hasFailed ? `<button type="button" class="btn btn-secondary btn-sm history-retry-btn" data-id="${post.id}">Retry Failed</button>` : ''}
              <button type="button" class="btn btn-danger-ghost btn-sm delete-post-btn" data-id="${post.id}">Delete</button>
            </div>
          </div>
          <div class="history-results">
            ${post.results.length ? post.results.map(r => `
              <div class="history-res-row">
                <strong>${PLATFORMS[r.platform]?.name || r.platform}</strong>
                <div style="display:flex;align-items:center;gap:8px">
                  ${statusBadge(r.status)}
                  ${r.status === 'success' && r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener">View ↗</a>` : ''}
                </div>
                ${r.error ? `<div class="history-res-err">${esc(r.error)}</div>` : ''}
              </div>
            `).join('') : '<div class="history-res-row"><span style="color:var(--ink-light)">Saved draft (not published yet)</span></div>'}
          </div>
        </div>
      `;
    }).join('');

    listEl.querySelectorAll('.history-retry-btn').forEach(btn => {
      btn.onclick = () => retryPost(Number(btn.dataset.id));
    });

    listEl.querySelectorAll('.reuse-btn').forEach(btn => {
      btn.onclick = () => {
        const post = state.historyPosts.find(p => p.id === Number(btn.dataset.id));
        if (!post) return;
        state.editingDraftId = post.post_status === 'draft' ? post.id : null;
        setCategory(post.category || 'general');
        quill.clipboard.dangerouslyPasteHTML(post.html || '');
        $('cta-type').value = post.cta_type || '';
        $('cta-url').value = post.cta_url || '';
        if (post.image) {
          state.image = post.image;
          state.imageOriginalName = post.image_original_name || post.image;
          state.imageUrl = resolveMediaUrl(post.imageUrl || post.image);
          $('thumb-img').src = state.imageUrl;
          $('thumb-name').textContent = state.imageOriginalName;
          $('thumb-meta').textContent = 'Loaded from database';
          $('dropzone-empty').classList.add('hide');
          $('dropzone-preview').classList.remove('hide');
        } else {
          clearImage();
        }
        switchView('compose');
        updateMetrics();
      };
    });

    listEl.querySelectorAll('.delete-post-btn').forEach(btn => {
      btn.onclick = async () => {
        await fetch(`/api/posts/${btn.dataset.id}`, { method: 'DELETE' });
        await Promise.all([loadHistory(), loadHealth()]);
      };
    });
  }

  // Database Health & Templates
  async function loadHealth() {
    try {
      const res = await fetch('/api/health');
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error('DB check failed');
      $('db-pill').classList.add('ok');
      $('db-pill').classList.remove('err');
      $('db-pill-text').textContent = `SQLite Connected (${data.counts.posts} posts)`;
    } catch {
      $('db-pill').classList.add('err');
      $('db-pill').classList.remove('ok');
      $('db-pill-text').textContent = 'DB Disconnected';
    }
  }

  async function loadTemplates() {
    const res = await fetch('/api/templates');
    state.templates = await res.json();
    const bar = $('template-bar');
    bar.innerHTML = `<span class="label-inline">Templates:</span>` + state.templates.map(tpl => `
      <span class="tpl-chip-wrap">
        <button type="button" class="tpl-btn" data-id="${tpl.id}">${esc(tpl.name)}</button>
        ${tpl.is_default ? '' : `<button type="button" class="tpl-del-btn" data-del="${tpl.id}" title="Delete template">&times;</button>`}
      </span>
    `).join('');

    bar.querySelectorAll('.tpl-btn').forEach(btn => {
      btn.onclick = () => {
        const tpl = state.templates.find(t => t.id === Number(btn.dataset.id));
        if (!tpl) return;
        setCategory(tpl.category || 'general');
        quill.clipboard.dangerouslyPasteHTML(tpl.html || '');
        $('cta-type').value = tpl.cta_type || '';
        $('cta-url').value = tpl.cta_url || '';
        showError('');
        updateMetrics();
      };
    });

    bar.querySelectorAll('.tpl-del-btn').forEach(btn => {
      btn.onclick = async () => {
        await fetch(`/api/templates/${btn.dataset.del}`, { method: 'DELETE' });
        await Promise.all([loadTemplates(), loadHealth()]);
      };
    });
  }

  async function saveCurrentAsTemplate() {
    showError('');
    if (!getPlainText()) return showError('Write content in the editor before saving a template.');
    const name = window.prompt('Name for this reusable template:');
    if (!name || !name.trim()) return;
    const res = await fetch('/api/templates', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: name.trim(),
        category: state.category,
        html: quill.root.innerHTML,
        ctaType: $('cta-type').value || null,
        ctaUrl: $('cta-url').value.trim() || null
      })
    });
    const data = await res.json();
    if (!res.ok) return showError(data.error || 'Could not save template.');
    await Promise.all([loadTemplates(), loadHealth()]);
  }

  async function saveDraft() {
    showError('');
    if (state.isUploading) {
      return showError('Please wait for the image upload to finish before saving a draft.');
    }
    if (!getPlainText() && !state.image) {
      return showError('Write post content or attach an image before saving a draft.');
    }
    const res = await fetch('/api/drafts', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        id: state.editingDraftId,
        html: quill.root.innerHTML,
        category: state.category,
        image: state.imageUrl || state.image,
        imageUrl: state.imageUrl,
        imageOriginalName: state.imageOriginalName,
        ctaType: $('cta-type').value || null,
        ctaUrl: $('cta-url').value.trim() || null
      })
    });
    const data = await res.json();
    if (!res.ok) return showError(data.error || 'Could not save draft.');
    state.editingDraftId = data.id;
    $('status-card').classList.remove('hide');
    if ($('sandbox-share-kit')) $('sandbox-share-kit').classList.add('hide');
    $('retry-all-btn').classList.add('hide');
    $('status-subtitle').textContent = 'Draft saved in SQLite database';
    $('status-list').innerHTML = `<div class="status-item"><div class="status-row"><strong>Draft #${data.id}</strong><span class="badge pending">Saved</span></div><div class="status-detail">Find it anytime under Publishing History → Saved drafts.</div></div>`;
    await loadHealth();
  }

  async function switchPublishingMode(mode) {
    try {
      const res = await fetch('/api/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode })
      });
      if (res.ok) {
        await Promise.all([loadConfig(), loadHealth()]);
      }
    } catch {
      showError('Could not update publishing mode.');
    }
  }

  // Config / Mode Modal
  async function loadConfig() {
    try {
      const res = await fetch('/api/config');
      state.config = await res.json();
      const isLive = state.config.mode === 'live';
      $('mode-pill').classList.toggle('live', isLive);
      $('mode-pill-text').textContent = isLive ? 'Live API Mode' : 'Sandbox Mode';
      $('sandbox-helper').classList.toggle('hide', isLive);
      updateDeliveryModeBar();

      if (!isLive) {
        $('sim-fail-checks').innerHTML = Object.entries(PLATFORMS).map(([k, p]) => `
          <label><input type="checkbox" value="${k}" ${state.simulateFailures.has(k) ? 'checked' : ''}> Fail ${p.name}</label>
        `).join('');
        $('sim-fail-checks').querySelectorAll('input').forEach(cb => {
          cb.onchange = () => {
            if (cb.checked) state.simulateFailures.add(cb.value);
            else state.simulateFailures.delete(cb.value);
          };
        });
      }
      renderPlatforms();
      renderPreviews();
    } catch {
      $('mode-pill-text').textContent = 'Offline';
    }
  }

  function normalizeProfileInput(key, raw) {
    const val = (raw || '').trim();
    if (!val) return null;

    if (/^https?:\/\//i.test(val)) {
      try {
        const u = new URL(val);
        const seg = u.pathname.split('/').filter(Boolean).pop() || u.hostname;
        const fbId = key === 'facebook' && seg === 'profile.php' ? u.searchParams.get('id') : null;
        const name = fbId ? `Page ${fbId}` : (key === 'instagram' ? `@${seg.replace(/^@/, '')}` : seg);
        return { name, url: val };
      } catch {
        return { name: val, url: PLATFORMS[key].defaultUrl };
      }
    }

    const clean = val.replace(/^@+/, '').replace(/\s+/g, '');
    if (key === 'instagram') {
      return { name: `@${clean}`, url: `https://www.instagram.com/${clean}/` };
    }
    if (key === 'facebook') {
      return { name: val, url: `https://www.facebook.com/${clean}/` };
    }
    if (key === 'linkedin') {
      return { name: val, url: `https://www.linkedin.com/in/${clean}/` };
    }
    return { name: val, url: PLATFORMS.gmb.defaultUrl };
  }

  function openConfigModal(focusPlatform = null) {
    const cfg = state.config;
    const fields = cfg.fields || {};

    const platformSections = [
      {
        key: 'instagram',
        placeholder: '@yourshop or https://www.instagram.com/yourshop/',
        nameEnv: 'IG_ACCOUNT_NAME',
        urlEnv: 'IG_ACCOUNT_URL',
        oauth: {
          startUrl: '/auth/instagram/start',
          callbackPath: '/auth/instagram/callback',
          focusInputId: 'cfg-instagram-IG_APP_ID',
          connectedLabel: 'Connected via Instagram OAuth',
          connectLabel: 'Login with Instagram',
          reconnectLabel: 'Reconnect Instagram Login',
          setupLabel: 'Save App ID/Secret & Login'
        },
        apiFields: [
          ['IG_APP_ID', 'Meta / Instagram App ID (for 1-click Login)'],
          ['IG_APP_SECRET', 'Meta / Instagram App Secret'],
          ['IG_CONFIG_ID', 'Unified Login Configuration ID (from Meta Dashboard)'],
          ['IG_LOGIN_USER_ID', 'Instagram Login User ID (auto-filled by OAuth)'],
          ['IG_USER_TOKEN', 'Instagram User Access Token (auto-filled by OAuth)'],
          ['META_IG_USER_ID', 'Or Unified / FB-linked IG Business Account ID'],
          ['META_PAGE_TOKEN', 'Or Meta Page / Unified Access Token']
        ]
      },
      {
        key: 'facebook',
        placeholder: 'Your Page name or https://www.facebook.com/yourpage/',
        nameEnv: 'FB_ACCOUNT_NAME',
        urlEnv: 'FB_ACCOUNT_URL',
        apiFields: [
          ['META_PAGE_ID', 'Facebook Page ID'],
          ['META_PAGE_TOKEN', 'Meta Page Access Token']
        ]
      },
      {
        key: 'gmb',
        placeholder: 'Business name or https://business.google.com/...',
        nameEnv: 'GMB_ACCOUNT_NAME',
        urlEnv: 'GMB_ACCOUNT_URL',
        oauth: {
          startUrl: '/auth/google/start',
          callbackPath: '/auth/google/callback',
          focusInputId: 'cfg-gmb-GOOGLE_CLIENT_ID',
          connectedLabel: 'Connected via Google OAuth',
          connectLabel: 'Login with Google',
          reconnectLabel: 'Reconnect Google Login',
          setupLabel: 'Save Client ID/Secret & Login'
        },
        apiFields: [
          ['GOOGLE_CLIENT_ID', 'Google OAuth Client ID'],
          ['GOOGLE_CLIENT_SECRET', 'Google OAuth Client Secret'],
          ['GOOGLE_REFRESH_TOKEN', 'Google OAuth Refresh Token (auto-filled by OAuth)'],
          ['GMB_ACCOUNT_ID', 'GMB Account ID (auto-detected if blank)'],
          ['GMB_LOCATION_ID', 'GMB Location ID (auto-detected if blank)']
        ]
      },
      {
        key: 'linkedin',
        placeholder: 'yourname or https://www.linkedin.com/in/yourname/',
        nameEnv: 'LINKEDIN_ACCOUNT_NAME',
        urlEnv: 'LINKEDIN_ACCOUNT_URL',
        oauth: {
          startUrl: '/auth/linkedin/start',
          callbackPath: '/auth/linkedin/callback',
          focusInputId: 'cfg-linkedin-LINKEDIN_CLIENT_ID',
          connectedLabel: 'Connected via LinkedIn OAuth',
          connectLabel: 'Login with LinkedIn',
          reconnectLabel: 'Reconnect LinkedIn Login',
          setupLabel: 'Save Client ID/Secret & Login'
        },
        apiFields: [
          ['LINKEDIN_CLIENT_ID', 'LinkedIn App Client ID (for 1-click Login)'],
          ['LINKEDIN_CLIENT_SECRET', 'LinkedIn App Client Secret'],
          ['LINKEDIN_TOKEN', 'LinkedIn OAuth Bearer Token (auto-filled by OAuth)'],
          ['LINKEDIN_AUTHOR_URN', 'LinkedIn Author URN (auto-detected if blank)']
        ]
      }
    ];

    const renderInput = (secKey, [k, label]) => {
      const info = fields[k] || {};
      const inputId = `cfg-${secKey}-${k}`;
      const placeholder = info.isSet
        ? `Saved (${info.preview}) — leave blank to keep`
        : `Enter ${k}`;
      return `
        <div class="cfg-field">
          <label for="${inputId}">${esc(label)} <code>${k}</code></label>
          <input id="${inputId}" data-envkey="${k}" type="${info.isSecret ? 'password' : 'text'}" value="${!info.isSecret ? esc(info.preview || '') : ''}" placeholder="${esc(placeholder)}">
        </div>
      `;
    };

    $('config-modal-body').innerHTML = `
      <p style="margin-top:0;font-size:0.84rem;color:var(--ink-muted)">
        Choose whether <strong>Submit &amp; Publish</strong> opens your profile with a copied caption (<strong>Sandbox</strong>) or directly posts your picture &amp; text to each account (<strong>Live</strong>).
      </p>
      <form id="config-form" class="cfg-form-grid">
        <div class="cfg-row focused">
          <div class="cfg-field">
            <label for="cfg-mode">Publishing Mode</label>
            <select id="cfg-mode">
              <option value="sandbox" ${cfg.mode === 'sandbox' ? 'selected' : ''}>Profile Link + Copy Caption (Sandbox — simulated)</option>
              <option value="live" ${cfg.mode === 'live' ? 'selected' : ''}>Live (Official Platform APIs — posts directly)</option>
            </select>
          </div>
          <div class="cfg-field" style="margin-top:10px">
            <label for="cfg-base-url">Public Base URL (used for public image links on Instagram &amp; GMB)</label>
            <input id="cfg-base-url" type="url" value="${esc(cfg.publicBaseUrl || '')}" placeholder="https://your-domain.com">
          </div>
        </div>
        ${platformSections.map(sec => {
      const pMeta = cfg.platforms?.[sec.key] || {};
      const acct = getAccountInfo(sec.key);
      const isFocused = focusPlatform === sec.key;
      const shouldOpenApi = isFocused || (cfg.mode === 'live' && !pMeta.configured);
      const savedProfile = fields[sec.urlEnv]?.isSet
        ? fields[sec.urlEnv].preview
        : (fields[sec.nameEnv]?.isSet ? fields[sec.nameEnv].preview : '');
      return `
            <div id="cfg-section-${sec.key}" class="cfg-row ${isFocused ? 'focused' : ''}">
              <div class="cfg-head">
                <div style="display:flex;align-items:center;gap:8px">
                  <div class="platform-icon ${PLATFORMS[sec.key].iconClass}" style="width:24px;height:24px;border-radius:7px">${PLATFORMS[sec.key].svg}</div>
                  <strong>${esc(PLATFORMS[sec.key].name)}</strong>
                  <a class="plat-link" href="${esc(acct.accountUrl)}" target="_blank" rel="noopener">Open ↗</a>
                </div>
                <span class="badge ${pMeta.configured ? 'success' : 'pending'}">${pMeta.configured ? 'Direct Photo API Ready' : 'Profile Link Only'}</span>
              </div>
              <div class="cfg-field">
                <label for="cfg-profile-${sec.key}">Profile Handle or Link</label>
                <input id="cfg-profile-${sec.key}" data-profile-for="${sec.key}" type="text" value="${esc(savedProfile)}" placeholder="${esc(sec.placeholder)}">
              </div>
              ${sec.oauth ? `
                <div style="margin-top:8px;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
                  <span style="font-size:0.76rem;color:var(--ink-light)">
                    ${pMeta.oauthConnected ? esc(sec.oauth.connectedLabel) : `OAuth Redirect URI: <code>${esc(window.location.origin)}${esc(sec.oauth.callbackPath)}</code>`}
                  </span>
                  <button type="button" class="btn btn-secondary btn-sm oauth-connect-btn" data-oauth-key="${sec.key}">
                    ${esc(pMeta.oauthReady ? (pMeta.oauthConnected ? sec.oauth.reconnectLabel : sec.oauth.connectLabel) : sec.oauth.setupLabel)}
                  </button>
                </div>
              ` : ''}
              <details id="cfg-api-details-${sec.key}" class="sandbox-helper plat-api-details" ${shouldOpenApi ? 'open' : ''}>
                <summary>${esc(PLATFORMS[sec.key].name)} Official API Credentials (${pMeta.configured ? 'Configured' : 'Setup required for Live'})</summary>
                <div class="cfg-form-grid" style="margin-top:8px">
                  ${sec.apiFields.map(field => renderInput(sec.key, field)).join('')}
                </div>
              </details>
            </div>
          `;
    }).join('')}

        <div class="modal-actions">
          <button type="button" id="cancel-config-btn" class="btn btn-secondary btn-sm">Cancel</button>
          <button type="submit" class="btn btn-primary btn-sm">Save Accounts</button>
        </div>
      </form>
    `;

    $('cancel-config-btn').onclick = () => $('config-modal').classList.add('hide');

    const saveConfigFromForm = async () => {
      const values = {};

      platformSections.forEach(sec => {
        const raw = $(`cfg-profile-${sec.key}`)?.value || '';
        const parsed = normalizeProfileInput(sec.key, raw);
        if (parsed) {
          values[sec.nameEnv] = parsed.name;
          values[sec.urlEnv] = parsed.url;
        }
      });

      $('config-form').querySelectorAll('[data-envkey]').forEach(input => {
        const val = input.value.trim();
        if (val) values[input.dataset.envkey] = val;
      });
      const res = await fetch('/api/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          mode: $('cfg-mode').value,
          publicBaseUrl: $('cfg-base-url').value.trim(),
          values
        })
      });
      if (res.ok) {
        await Promise.all([loadConfig(), loadHealth()]);
      }
      return res.ok;
    };

    $('config-form').querySelectorAll('.oauth-connect-btn').forEach(btn => {
      btn.onclick = async () => {
        const key = btn.dataset.oauthKey;
        const sec = platformSections.find(s => s.key === key);
        if (!sec?.oauth) return;
        await saveConfigFromForm();
        if (state.config?.platforms?.[key]?.oauthReady) {
          window.location.href = sec.oauth.startUrl;
        } else {
          const det = $(`cfg-api-details-${key}`);
          if (det) det.open = true;
          const focusEl = $(sec.oauth.focusInputId);
          if (focusEl) focusEl.focus();
        }
      };
    });

    $('config-form').onsubmit = async e => {
      e.preventDefault();
      if (await saveConfigFromForm()) {
        $('config-modal').classList.add('hide');
      }
    };

    $('config-modal').classList.remove('hide');
    if (focusPlatform) {
      const target = document.getElementById(`cfg-section-${focusPlatform}`);
      if (target) target.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }

  function setCategory(cat) {
    state.category = cat;
    document.querySelectorAll('.category-row .chip').forEach(c => {
      c.classList.toggle('active', c.dataset.category === cat);
    });
  }

  function switchView(view) {
    const isCompose = view === 'compose';
    $('view-compose').classList.toggle('hide', !isCompose);
    $('view-history').classList.toggle('hide', isCompose);
    $('tab-compose').classList.toggle('active', isCompose);
    $('tab-history').classList.toggle('active', !isCompose);
    if (!isCompose) loadHistory();
  }

  // Event Wiring
  $('tab-compose').onclick = () => switchView('compose');
  $('tab-history').onclick = () => switchView('history');

  document.querySelectorAll('.category-row .chip').forEach(chip => {
    chip.onclick = () => setCategory(chip.dataset.category);
  });

  $('save-template-btn').onclick = saveCurrentAsTemplate;

  $('clear-editor-btn').onclick = () => {
    state.editingDraftId = null;
    setCategory('promotional');
    quill.setContents([]);
    $('cta-type').value = '';
    $('cta-url').value = '';
    clearImage();
    showError('');
    $('status-card').classList.add('hide');
    updateMetrics();
  };

  $('toggle-emoji-btn').onclick = () => {
    $('emoji-drawer').classList.toggle('hide');
    $('hashtag-drawer').classList.add('hide');
    $('link-drawer').classList.add('hide');
  };

  $('toggle-hashtag-btn').onclick = () => {
    $('hashtag-drawer').classList.toggle('hide');
    $('emoji-drawer').classList.add('hide');
    $('link-drawer').classList.add('hide');
  };

  $('open-link-btn').onclick = () => {
    $('link-drawer').classList.toggle('hide');
    $('emoji-drawer').classList.add('hide');
    $('hashtag-drawer').classList.add('hide');
  };

  $('add-hashtag-btn').onclick = addCustomHashtag;
  $('custom-hashtag-input').onkeydown = e => {
    if (e.key === 'Enter') {
      e.preventDefault();
      addCustomHashtag();
    }
  };

  $('insert-link-confirm').onclick = () => {
    const url = $('link-url-input').value.trim();
    const label = $('link-text-input').value.trim() || url;
    if (!/^https?:\/\//i.test(url)) {
      return showError('Please enter a valid link starting with http:// or https://');
    }
    showError('');
    quill.focus();
    const range = quill.getSelection(true) || { index: quill.getLength() - 1, length: 0 };
    quill.insertText(range.index, label, 'link', url);
    quill.insertText(range.index + label.length, ' ');
    quill.setSelection(range.index + label.length + 1);
    $('link-url-input').value = '';
    $('link-text-input').value = '';
    $('link-drawer').classList.add('hide');
  };

  // Dropzone events
  const dz = $('dropzone');
  dz.onclick = e => {
    if (e.target.closest('button')) return;
    $('file-input').click();
  };
  dz.ondragover = e => { e.preventDefault(); dz.classList.add('dragover'); };
  dz.ondragleave = () => dz.classList.remove('dragover');
  dz.ondrop = e => {
    e.preventDefault();
    dz.classList.remove('dragover');
    if (e.dataTransfer.files?.[0]) uploadImageFile(e.dataTransfer.files[0]);
  };
  $('file-input').onchange = e => {
    if (e.target.files?.[0]) uploadImageFile(e.target.files[0]);
  };
  $('replace-img-btn').onclick = () => $('file-input').click();
  $('remove-img-btn').onclick = clearImage;

  $('select-all-btn').onclick = () => {
    state.selectedPlatforms = Object.keys(PLATFORMS);
    renderPlatforms();
    renderPreviews();
  };

  $('clear-all-btn').onclick = () => {
    state.selectedPlatforms = [];
    renderPlatforms();
    renderPreviews();
  };

  $('preview-btn').onclick = () => {
    showError('');
    if (!state.selectedPlatforms.length) return showError('Select at least one platform to preview.');
    if (!getPlainText() && !state.image) return showError('Write post content or attach an image to preview.');
    renderPreviews();
    $('preview-card').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  };

  $('save-draft-btn').onclick = saveDraft;
  $('publish-btn').onclick = publishPost;
  $('open-all-accounts-btn').onclick = () => {
    if (state.lastPublishPost) openPublishedUrls(state.lastPublishPost.results || []);
  };
  $('retry-all-btn').onclick = () => {
    if (state.lastPublishPost) retryPost(state.lastPublishPost.id);
  };

  $('cta-type').onchange = renderPreviews;
  $('cta-url').oninput = renderPreviews;

  $('filter-post-status').onchange = loadHistory;
  $('history-search').oninput = loadHistory;
  $('filter-category').onchange = loadHistory;
  $('filter-platform').onchange = loadHistory;
  $('filter-status').onchange = loadHistory;

  $('mode-pill').onclick = () => openConfigModal();
  if ($('quick-mode-sandbox')) $('quick-mode-sandbox').onclick = () => switchPublishingMode('sandbox');
  if ($('quick-mode-live')) $('quick-mode-live').onclick = () => switchPublishingMode('live');
  $('close-config-modal').onclick = () => $('config-modal').classList.add('hide');
  $('config-modal').onclick = e => {
    if (e.target === $('config-modal')) $('config-modal').classList.add('hide');
  };

  quill.on('text-change', updateMetrics);

  async function resumePendingPublish(pending) {
    setCategory(pending.category || 'general');
    quill.clipboard.dangerouslyPasteHTML(pending.html || '');
    $('cta-type').value = pending.ctaType || '';
    $('cta-url').value = pending.ctaUrl || '';
    state.editingDraftId = pending.draftId || null;
    if (pending.image || pending.imageUrl) {
      state.image = pending.imageUrl || pending.image;
      state.imageOriginalName = pending.imageOriginalName || pending.image;
      state.imageUrl = resolveMediaUrl(pending.imageUrl || pending.image);
      $('thumb-img').src = state.imageUrl;
      $('thumb-name').textContent = state.imageOriginalName;
      $('thumb-meta').textContent = 'Ready to publish';
      $('dropzone-empty').classList.add('hide');
      $('dropzone-preview').classList.remove('hide');
    }
    state.selectedPlatforms = Array.isArray(pending.platforms) ? pending.platforms : ['instagram'];
    updateMetrics();
    await publishPost();
  }

  // Handle OAuth callback notices
  const urlParams = new URLSearchParams(window.location.search);
  const igUserConnected = urlParams.get('ig_connected');
  const liUserConnected = urlParams.get('li_connected');
  const gmbUserConnected = urlParams.get('gmb_connected');
  const authErrorParam = urlParams.get('auth_error');
  if (igUserConnected || liUserConnected || gmbUserConnected) {
    window.history.replaceState({}, '', '/');
  } else if (authErrorParam) {
    sessionStorage.removeItem('pendingPublish');
    showError(authErrorParam);
    window.history.replaceState({}, '', '/');
  }

  // Initial render
  renderEmojis();
  renderHashtagPacks();
  renderPlatforms();
  renderPreviews();
  loadHealth();
  loadTemplates();
  loadConfig().then(async () => {
    if (igUserConnected) {
      const rawPending = sessionStorage.getItem('pendingPublish');
      if (rawPending) {
        sessionStorage.removeItem('pendingPublish');
        try {
          await resumePendingPublish(JSON.parse(rawPending));
          return;
        } catch (err) {
          showError(err.message);
        }
      }
      const notice = $('status-notice');
      $('status-card').classList.remove('hide');
      $('status-subtitle').textContent = 'Instagram Connected';
      notice.textContent = `Logged in as @${igUserConnected} via Instagram! Mode is now Live — select Instagram, attach a photo, and click Submit & Publish.`;
      notice.classList.remove('hide');
    } else if (liUserConnected || gmbUserConnected) {
      const label = liUserConnected ? `LinkedIn (${liUserConnected})` : `Google Business Profile (${gmbUserConnected})`;
      const notice = $('status-notice');
      $('status-card').classList.remove('hide');
      $('status-subtitle').textContent = `${label} Connected`;
      notice.textContent = `Connected ${label}! Mode is now Live — select your platforms and click Submit & Publish.`;
      notice.classList.remove('hide');
    }
  });
  loadHistory();
})();
