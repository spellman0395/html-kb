(() => {
  'use strict';

  const root = document.getElementById('pdf-app');
  if (!root) return;

  const pagesContainer = document.getElementById('pdf-pages');
  const statusBox = document.getElementById('pdf-status');
  const pageInput = document.getElementById('pdf-page-input');
  const pageTotal = document.getElementById('pdf-page-total');
  const prevButton = document.getElementById('pdf-prev');
  const nextButton = document.getElementById('pdf-next');
  const zoomInButton = document.getElementById('pdf-zoom-in');
  const zoomOutButton = document.getElementById('pdf-zoom-out');
  const zoomLabel = document.getElementById('pdf-zoom-label');
  const fitButton = document.getElementById('pdf-fit-width');
  const pdfUrl = root.dataset.pdfUrl;
  const fallbackUrl = root.dataset.fallbackUrl || pdfUrl;

  const showFatal = (message) => {
    if (!statusBox) return;
    statusBox.classList.remove('is-hidden');
    statusBox.classList.add('is-error');
    statusBox.textContent = '';

    const text = document.createElement('div');
    text.textContent = message;
    statusBox.appendChild(text);

    const link = document.createElement('a');
    link.href = fallbackUrl;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.textContent = 'Открыть PDF в новой вкладке';
    statusBox.appendChild(link);
  };

  if (!window.pdfjsLib || !pagesContainer) {
    showFatal('Не удалось загрузить встроенный просмотрщик PDF.');
    return;
  }

  const pdfjsLib = window.pdfjsLib;
  pdfjsLib.GlobalWorkerOptions.workerSrc = '/static/pdfjs/pdf.worker.min.js';

  const MIN_ZOOM = 0.4;
  const MAX_ZOOM = 3.2;
  const ZOOM_STEP = 1.15;
  const MAX_CANVAS_PIXELS = 16_000_000;

  let pdfDoc = null;
  let views = [];
  let baseFitScale = 1;
  let maxBaseWidth = 0;
  let zoomFactor = 1;
  let currentPage = 1;
  let observer = null;
  let scrollScheduled = false;
  let resizeTimer = null;
  const visibleViews = new Set();

  const effectiveScale = () => baseFitScale * zoomFactor;

  const computeFitScale = () => {
    const style = window.getComputedStyle(pagesContainer);
    const padding =
      (parseFloat(style.paddingLeft) || 0) + (parseFloat(style.paddingRight) || 0);
    const available = Math.max(200, pagesContainer.clientWidth - padding - 2);
    const width = maxBaseWidth > 0 ? maxBaseWidth : 612;
    return Math.max(0.15, Math.min(2.2, available / width));
  };

  const updateToolbar = () => {
    if (!pdfDoc) return;
    pageTotal.textContent = String(pdfDoc.numPages);
    if (document.activeElement !== pageInput) {
      pageInput.value = String(currentPage);
    }
    prevButton.disabled = currentPage <= 1;
    nextButton.disabled = currentPage >= pdfDoc.numPages;
    zoomLabel.textContent = `${Math.round(zoomFactor * 100)}%`;
  };

  const layoutView = (view) => {
    const scale = effectiveScale();
    const width = Math.max(1, Math.floor(view.baseW * scale));
    const height = Math.max(1, Math.floor(view.baseH * scale));
    view.wrapper.style.width = `${width}px`;
    view.wrapper.style.height = `${height}px`;
    if (view.rendered) {
      view.canvas.style.width = `${width}px`;
      view.canvas.style.height = `${height}px`;
    }
  };

  const applyLayout = () => {
    baseFitScale = computeFitScale();
    for (const view of views) {
      layoutView(view);
    }
    updateToolbar();
  };

  const updateCurrentPage = () => {
    if (!views.length) return;
    const marker = Math.max(90, window.innerHeight * 0.35);
    let page = 1;
    for (const view of views) {
      const rect = view.wrapper.getBoundingClientRect();
      if (rect.top <= marker) page = view.num;
      else break;
    }
    if (page !== currentPage) {
      currentPage = page;
      updateToolbar();
    } else if (document.activeElement !== pageInput) {
      pageInput.value = String(currentPage);
    }
  };

  const goToPage = (number) => {
    if (!views.length) return;
    const target = Math.max(1, Math.min(views.length, number));
    currentPage = target;
    updateToolbar();
    views[target - 1].wrapper.scrollIntoView({ block: 'start', behavior: 'auto' });
  };

  const loadPageForView = async (view) => {
    if (view.page) return view.page;
    const page = await pdfDoc.getPage(view.num);
    view.page = page;
    const viewport = page.getViewport({ scale: 1 });
    view.baseW = viewport.width;
    view.baseH = viewport.height;
    if (viewport.width > maxBaseWidth) {
      maxBaseWidth = viewport.width;
      baseFitScale = computeFitScale();
    }
    layoutView(view);
    return page;
  };

  const renderPage = async (view) => {
    if (!pdfDoc) return;
    const scale = effectiveScale();
    if (view.rendered && Math.abs(view.renderedScale - scale) < 1e-4) return;
    if (view.rendering) {
      view.pendingScale = scale;
      return;
    }

    view.rendering = true;
    view.pendingScale = null;
    try {
      const page = await loadPageForView(view);
      const currentScale = effectiveScale();
      if (Math.abs(currentScale - scale) > 1e-4) {
        view.pendingScale = currentScale;
        return;
      }

      const viewport = page.getViewport({ scale });
      const cssWidth = Math.max(1, Math.floor(viewport.width));
      const cssHeight = Math.max(1, Math.floor(viewport.height));
      let outputScale = Math.min(window.devicePixelRatio || 1, 2);
      const pixels = cssWidth * cssHeight * outputScale * outputScale;
      if (pixels > MAX_CANVAS_PIXELS) {
        outputScale *= Math.sqrt(MAX_CANVAS_PIXELS / pixels);
      }

      const canvas = view.canvas;
      canvas.width = Math.max(1, Math.floor(cssWidth * outputScale));
      canvas.height = Math.max(1, Math.floor(cssHeight * outputScale));
      canvas.style.width = `${cssWidth}px`;
      canvas.style.height = `${cssHeight}px`;
      view.wrapper.style.width = `${cssWidth}px`;
      view.wrapper.style.height = `${cssHeight}px`;

      const context = canvas.getContext('2d', { alpha: false });
      context.save();
      context.fillStyle = '#ffffff';
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.restore();

      const task = page.render({
        canvasContext: context,
        viewport,
        transform: outputScale !== 1 ? [outputScale, 0, 0, outputScale, 0, 0] : null,
        background: '#ffffff',
      });
      view.task = task;
      await task.promise;

      view.rendered = true;
      view.renderedScale = scale;
      view.wrapper.classList.add('is-rendered');
    } catch (err) {
      if (err && err.name !== 'RenderingCancelledException') {
        console.error('PDF render error on page', view.num, err);
        view.wrapper.classList.add('is-error');
      }
    } finally {
      view.rendering = false;
      view.task = null;
      const pending = view.pendingScale;
      view.pendingScale = null;
      if (pending !== null && visibleViews.has(view)) {
        if (!view.rendered || Math.abs(view.renderedScale - pending) > 1e-4) {
          renderPage(view);
        }
      }
    }
  };

  const rerenderVisible = () => {
    const scale = effectiveScale();
    for (const view of views) {
      if (!visibleViews.has(view)) {
        if (view.rendering && view.task) {
          try {
            view.task.cancel();
          } catch (_err) {
            /* ignore */
          }
          view.pendingScale = null;
        }
        continue;
      }
      if (view.rendering) {
        if (view.task) {
          try {
            view.task.cancel();
          } catch (_err) {
            /* ignore */
          }
        }
        view.pendingScale = scale;
      } else if (!view.rendered || Math.abs(view.renderedScale - scale) > 1e-4) {
        renderPage(view);
      }
    }
  };

  const setZoom = (factor) => {
    zoomFactor = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, factor));
    applyLayout();
    rerenderVisible();
  };

  const createView = (number, pageObject, baseW, baseH) => {
    const wrapper = document.createElement('div');
    wrapper.className = 'pdf-page';
    wrapper.dataset.page = String(number);

    const canvas = document.createElement('canvas');
    canvas.setAttribute('aria-label', `Страница ${number}`);
    wrapper.appendChild(canvas);
    pagesContainer.appendChild(wrapper);

    const view = {
      num: number,
      wrapper,
      canvas,
      page: pageObject,
      baseW,
      baseH,
      rendered: false,
      renderedScale: 0,
      rendering: false,
      pendingScale: null,
      task: null,
    };
    layoutView(view);
    return view;
  };

  const setupObserver = () => {
    observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          const number = Number(entry.target.dataset.page);
          const view = views[number - 1];
          if (!view) continue;
          if (entry.isIntersecting) {
            visibleViews.add(view);
            renderPage(view);
          } else {
            visibleViews.delete(view);
          }
        }
        updateCurrentPage();
      },
      { root: null, rootMargin: '600px 0px 600px 0px', threshold: 0.01 }
    );
    for (const view of views) {
      observer.observe(view.wrapper);
    }
  };

  window.addEventListener(
    'scroll',
    () => {
      if (scrollScheduled) return;
      scrollScheduled = true;
      window.requestAnimationFrame(() => {
        scrollScheduled = false;
        updateCurrentPage();
      });
    },
    { passive: true }
  );

  window.addEventListener('resize', () => {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(() => {
      applyLayout();
      rerenderVisible();
    }, 120);
  });

  prevButton.addEventListener('click', () => goToPage(currentPage - 1));
  nextButton.addEventListener('click', () => goToPage(currentPage + 1));
  zoomInButton.addEventListener('click', () => setZoom(zoomFactor * ZOOM_STEP));
  zoomOutButton.addEventListener('click', () => setZoom(zoomFactor / ZOOM_STEP));
  fitButton.addEventListener('click', () => setZoom(1));

  const commitPageInput = () => {
    const value = Number.parseInt(pageInput.value, 10);
    if (Number.isFinite(value)) {
      goToPage(value);
    } else {
      updateToolbar();
    }
  };
  pageInput.addEventListener('change', commitPageInput);
  pageInput.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      commitPageInput();
      pageInput.blur();
    }
  });
  pageInput.addEventListener('focus', () => pageInput.select());
  pageInput.addEventListener('blur', () => {
    window.setTimeout(updateToolbar, 0);
  });

  const init = async () => {
    try {
      const loadingTask = pdfjsLib.getDocument({
        url: pdfUrl,
        cMapUrl: '/static/pdfjs/cmaps/',
        cMapPacked: true,
        standardFontDataUrl: '/static/pdfjs/standard_fonts/',
        isEvalSupported: false,
      });
      pdfDoc = await loadingTask.promise;
      const numPages = pdfDoc.numPages;

      let prefetched;
      if (numPages <= 200) {
        const promises = [];
        for (let i = 1; i <= numPages; i += 1) promises.push(pdfDoc.getPage(i));
        prefetched = await Promise.all(promises);
      } else {
        prefetched = [await pdfDoc.getPage(1)];
      }

      const dimensions = prefetched.map((page) => {
        const viewport = page.getViewport({ scale: 1 });
        return { page, baseW: viewport.width, baseH: viewport.height };
      });
      maxBaseWidth = Math.max(...dimensions.map((d) => d.baseW), 1);
      const first = dimensions[0];
      baseFitScale = computeFitScale();

      views = [];
      for (let i = 0; i < numPages; i += 1) {
        const dim = dimensions[i] || {
          page: null,
          baseW: first.baseW,
          baseH: first.baseH,
        };
        views.push(createView(i + 1, dim.page, dim.baseW, dim.baseH));
      }

      pageTotal.textContent = String(numPages);
      statusBox.classList.add('is-hidden');
      // Пересчитываем масштаб после появления страниц: может появиться
      // вертикальная полоса прокрутки, и доступная ширина уменьшится.
      applyLayout();
      setupObserver();
      updateCurrentPage();
    } catch (err) {
      console.error('PDF load error', err);
      showFatal('Не удалось открыть PDF-документ.');
    }
  };

  init();
})();
