(() => {
  'use strict';

  const root = document.getElementById('image-app');
  if (!root) return;

  const canvas = document.getElementById('image-canvas');
  const image = document.getElementById('image-viewer-img');
  const status = document.getElementById('image-status');
  const zoomLabel = document.getElementById('img-zoom-label');
  const zoomInButton = document.getElementById('img-zoom-in');
  const zoomOutButton = document.getElementById('img-zoom-out');
  const fitButton = document.getElementById('img-fit');
  const actualButton = document.getElementById('img-actual');

  const imageUrl = root.dataset.imageUrl;
  const fallbackUrl = root.dataset.fallbackUrl || imageUrl;

  const MIN_SCALE = 0.02;
  const MAX_SCALE = 8;

  let naturalWidth = 0;
  let naturalHeight = 0;
  let fitScale = 1;
  let scale = 1;
  let mode = 'fit';
  let resizeTimer = null;

  if (!canvas || !image || !status || !imageUrl) return;

  const showFatal = (message) => {
    status.classList.remove('is-hidden');
    status.classList.add('is-error');
    status.textContent = '';

    const text = document.createElement('div');
    text.textContent = message;
    status.appendChild(text);

    const link = document.createElement('a');
    link.href = fallbackUrl;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.textContent = 'Открыть изображение в новой вкладке';
    status.appendChild(link);

    canvas.hidden = true;
  };

  const clampScale = (value) => Math.max(MIN_SCALE, Math.min(MAX_SCALE, value));

  const computeFitScale = () => {
    const style = window.getComputedStyle(canvas);
    const padX =
      (parseFloat(style.paddingLeft) || 0) + (parseFloat(style.paddingRight) || 0);
    const padY =
      (parseFloat(style.paddingTop) || 0) + (parseFloat(style.paddingBottom) || 0);
    const availableWidth = Math.max(80, canvas.clientWidth - padX);
    const availableHeight = Math.max(80, canvas.clientHeight - padY);
    return Math.min(1, availableWidth / naturalWidth, availableHeight / naturalHeight);
  };

  const render = () => {
    const width = Math.max(1, Math.round(naturalWidth * scale));
    const height = Math.max(1, Math.round(naturalHeight * scale));
    image.style.width = `${width}px`;
    image.style.height = `${height}px`;
    zoomLabel.textContent = `${Math.round(scale * 100)}%`;
  };

  const applyFit = (resetScroll) => {
    fitScale = computeFitScale();
    scale = fitScale;
    mode = 'fit';
    render();
    if (resetScroll) {
      canvas.scrollTop = 0;
      canvas.scrollLeft = 0;
    }
  };

  const zoomBy = (factor) => {
    mode = 'manual';
    const centerX =
      (canvas.scrollLeft + canvas.clientWidth / 2) / Math.max(1, canvas.scrollWidth);
    const centerY =
      (canvas.scrollTop + canvas.clientHeight / 2) / Math.max(1, canvas.scrollHeight);
    scale = clampScale(scale * factor);
    render();
    canvas.scrollLeft = Math.round(centerX * canvas.scrollWidth - canvas.clientWidth / 2);
    canvas.scrollTop = Math.round(centerY * canvas.scrollHeight - canvas.clientHeight / 2);
  };

  zoomInButton.addEventListener('click', () => zoomBy(1.25));
  zoomOutButton.addEventListener('click', () => zoomBy(0.8));
  fitButton.addEventListener('click', () => applyFit(true));
  actualButton.addEventListener('click', () => {
    mode = 'manual';
    scale = 1;
    render();
    canvas.scrollTop = 0;
    canvas.scrollLeft = 0;
  });

  window.addEventListener('resize', () => {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(() => {
      if (mode === 'fit') {
        applyFit(false);
      } else {
        render();
      }
    }, 120);
  });

  image.addEventListener('load', () => {
    naturalWidth = image.naturalWidth;
    naturalHeight = image.naturalHeight;
    if (!naturalWidth || !naturalHeight) {
      showFatal('Не удалось определить размеры изображения.');
      return;
    }
    status.classList.add('is-hidden');
    canvas.hidden = false;
    mode = 'fit';
    applyFit(true);
  });

  image.addEventListener('error', () => {
    showFatal('Не удалось открыть изображение.');
  });

  image.src = imageUrl;
})();
