(() => {
  'use strict';

  const header = document.getElementById('open-header');
  const frame = document.getElementById('open-frame');
  const input = document.getElementById('open-file-input');
  const addLabel = document.getElementById('open-add-file-label');
  const listEl = document.getElementById('open-files-list');
  const statusEl = document.getElementById('open-upload-status');
  const articleId = input ? input.dataset.articleId : null;

  // ------------------------------------------------------------------
  // Прикрепление файлов прямо со страницы /open/<id>
  // ------------------------------------------------------------------

  const kbUnit = (unit) => (typeof window.KB_T === 'function' ? window.KB_T(unit) : unit);
  const formatBytes = (bytes) => {
    const n = Number(bytes) || 0;
    if (n < 1024) return `${Math.trunc(n)} ${kbUnit('Б')}`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1).replace('.', ',')} ${kbUnit('КБ')}`;
    if (n < 1024 * 1024 * 1024) {
      return `${(n / (1024 * 1024)).toFixed(1).replace('.', ',')} ${kbUnit('МБ')}`;
    }
    return `${(n / (1024 * 1024 * 1024)).toFixed(1).replace('.', ',')} ${kbUnit('ГБ')}`;
  };

  let statusTimer = 0;
  const setStatus = (message, kind = '') => {
    if (!statusEl) return;
    statusEl.textContent = message || '';
    statusEl.className = `open-upload-status${kind ? ` is-${kind}` : ''}`;
    window.clearTimeout(statusTimer);
    if (message && kind === 'ok') {
      statusTimer = window.setTimeout(() => {
        statusEl.textContent = '';
        statusEl.className = 'open-upload-status';
      }, 4000);
    }
  };

  const renderFiles = (files) => {
    if (!listEl) return;
    listEl.textContent = '';
    if (!Array.isArray(files) || files.length === 0) {
      const empty = document.createElement('span');
      empty.className = 'open-files-empty';
      empty.textContent = 'нет прикреплённых файлов';
      listEl.appendChild(empty);
      return;
    }
    for (const file of files) {
      const title = file.title || file.file_name || 'Файл';
      const link = document.createElement('a');
      link.className = 'open-file';
      link.href = file.url || `/file/${encodeURIComponent(file.file_id)}`;
      link.setAttribute('download', '');
      link.title = `Скачать «${title}»`;

      const icon = document.createElement('span');
      icon.className = 'open-file-icon';
      icon.textContent = '📄';
      link.appendChild(icon);

      const name = document.createElement('span');
      name.className = 'open-file-name';
      name.textContent = title;
      link.appendChild(name);

      const size = document.createElement('span');
      size.className = 'open-file-size';
      size.textContent = formatBytes(file.size);
      link.appendChild(size);

      const dl = document.createElement('span');
      dl.className = 'open-file-dl';
      dl.textContent = '↓';
      link.appendChild(dl);

      listEl.appendChild(link);
    }
  };

  const refreshFiles = async () => {
    const response = await fetch(`/api/article/${articleId}/attachments`, {
      cache: 'no-store',
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || 'Не удалось обновить список файлов');
    }
    renderFiles(data.files || []);
  };

  if (input && addLabel) {
    input.addEventListener('change', async () => {
      const files = Array.from(input.files || []);
      input.value = '';
      if (!files.length) return;
      addLabel.classList.add('is-loading');
      let uploaded = 0;
      let firstError = '';
      for (let index = 0; index < files.length; index += 1) {
        const file = files[index];
        setStatus(`Загрузка файлов: ${index + 1} из ${files.length}…`);
        try {
          const response = await fetch(`/api/article/${articleId}/file-link`, {
            method: 'POST',
            headers: {
              'Content-Type': file.type || 'application/octet-stream',
              'X-Filename': encodeURIComponent(file.name),
              'X-Title': encodeURIComponent(file.name),
            },
            body: file,
          });
          const data = await response.json().catch(() => ({}));
          if (!response.ok || data.ok === false) {
            throw new Error(data.error || 'Ошибка загрузки');
          }
          uploaded += 1;
        } catch (err) {
          if (!firstError) firstError = `${file.name}: ${err.message || 'ошибка'}`;
        }
      }
      addLabel.classList.remove('is-loading');
      if (uploaded > 0) {
        try {
          await refreshFiles();
        } catch (err) {
          setStatus(err.message, 'error');
          return;
        }
        setStatus(uploaded === 1 ? 'Файл добавлен' : `Добавлено файлов: ${uploaded}`, 'ok');
      } else {
        setStatus(firstError || 'Не удалось прикрепить файлы', 'error');
      }
    });
  }

  // ------------------------------------------------------------------
  // Прокрутка: шапка с файлами находится в обычном потоке и уезжает
  // вверх вместе с началом содержимого при прокрутке внутри iframe.
  // ------------------------------------------------------------------

  if (!frame || !header) return;

  let attachedWindow = null;
  let lastInnerScroll = 0;

  const readInnerScroll = () => {
    try {
      const win = frame.contentWindow;
      if (!win) return 0;
      const doc = win.document;
      if (!doc) return 0;
      let total = win.scrollY || doc.documentElement.scrollTop || doc.body.scrollTop || 0;
      const canvas = doc.getElementById('image-canvas');
      if (canvas) total += canvas.scrollTop || 0;
      return total;
    } catch {
      return 0;
    }
  };

  const onInnerScroll = () => {
    const current = readInnerScroll();
    const delta = current - lastInnerScroll;
    lastInnerScroll = current;
    if (!delta) return;
    const headerHeight = header.offsetHeight || 0;
    if (headerHeight <= 0) return;
    const target = Math.max(0, Math.min(headerHeight, window.scrollY + delta));
    if (target !== window.scrollY) window.scrollTo(0, target);
  };

  const attachFrameScroll = () => {
    try {
      const win = frame.contentWindow;
      if (!win || win === attachedWindow) return;
      attachedWindow = win;
      // capture=true ловит прокрутку не только окна, но и внутренних
      // контейнеров (например, области изображения).
      win.addEventListener('scroll', onInnerScroll, { capture: true, passive: true });
      lastInnerScroll = readInnerScroll();
    } catch {
      // Если содержимое недоступно (чужой origin) — шапка всё равно
      // прокручивается обычной прокруткой внешней страницы.
      attachedWindow = null;
    }
  };

  frame.addEventListener('load', attachFrameScroll);
  attachFrameScroll();
})();
