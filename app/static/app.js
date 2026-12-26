(() => {
  'use strict';

  const parseJson = async (response) => {
    try {
      return await response.json();
    } catch (_err) {
      return {};
    }
  };

  const request = async (url, options) => {
    const response = await fetch(url, options);
    const data = await parseJson(response);
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || 'Не удалось выполнить действие');
    }
    return data;
  };

  // Собственное окно подтверждения (не зависит от window.confirm,
  // который браузер может блокировать).
  let confirmUi = null;
  let activeConfirm = null;

  const ensureConfirmUi = () => {
    if (confirmUi) return confirmUi;
    const backdrop = document.createElement('div');
    backdrop.className = 'modal-backdrop';
    backdrop.hidden = true;
    backdrop.innerHTML = `
      <div class="modal modal-confirm" role="alertdialog" aria-modal="true"
           aria-labelledby="confirm-dialog-title" aria-describedby="confirm-dialog-text">
        <h2 id="confirm-dialog-title"></h2>
        <p class="modal-text" id="confirm-dialog-text"></p>
        <div class="modal-actions">
          <button type="button" class="btn" data-action="cancel">Отмена</button>
          <button type="button" class="btn btn-danger" data-action="confirm">Удалить</button>
        </div>
      </div>`;
    document.body.appendChild(backdrop);
    confirmUi = {
      backdrop,
      title: backdrop.querySelector('#confirm-dialog-title'),
      text: backdrop.querySelector('#confirm-dialog-text'),
      cancel: backdrop.querySelector('[data-action="cancel"]'),
      confirm: backdrop.querySelector('[data-action="confirm"]'),
    };
    return confirmUi;
  };

  const askConfirm = (title, message, confirmLabel = 'Удалить') =>
    new Promise((resolve) => {
      const ui = ensureConfirmUi();
      ui.title.textContent = title;
      ui.text.textContent = message;
      ui.confirm.textContent = confirmLabel;
      ui.backdrop.hidden = false;
      document.body.classList.add('modal-open');

      let settled = false;
      const finish = (result) => {
        if (settled) return;
        settled = true;
        ui.backdrop.hidden = true;
        document.body.classList.remove('modal-open');
        ui.confirm.removeEventListener('click', onConfirm);
        ui.cancel.removeEventListener('click', onCancel);
        ui.backdrop.removeEventListener('mousedown', onBackdrop);
        if (activeConfirm === finish) activeConfirm = null;
        resolve(result);
      };
      const onConfirm = () => finish(true);
      const onCancel = () => finish(false);
      const onBackdrop = (event) => {
        if (event.target === ui.backdrop) finish(false);
      };

      activeConfirm = finish;
      ui.confirm.addEventListener('click', onConfirm);
      ui.cancel.addEventListener('click', onCancel);
      ui.backdrop.addEventListener('mousedown', onBackdrop);
      window.requestAnimationFrame(() => ui.cancel.focus());
    });

  // Подтверждение опасных действий обычных форм.
  document.addEventListener('submit', async (event) => {
    const form = event.target.closest('form[data-confirm]');
    if (!form || form.dataset.confirmed === '1') return;
    event.preventDefault();
    const ok = await askConfirm('Подтвердите удаление', form.dataset.confirm);
    if (!ok) return;
    form.dataset.confirmed = '1';
    if (typeof form.requestSubmit === 'function') {
      form.requestSubmit();
    } else {
      form.submit();
    }
  });

  // Перемещение статьи в раздел с карточки или страницы статьи
  // (включая создание нового раздела прямо из списка).
  document.querySelectorAll('.js-quick-cat').forEach((select) => {
    select.dataset.prev = select.value;
  });

  document.addEventListener('change', async (event) => {
    const select = event.target.closest('.js-quick-cat');
    if (!select) return;
    const articleId = select.dataset.id;
    select.disabled = true;
    try {
      let categoryId;
      if (select.value === '__new__') {
        const name = window.prompt('Название нового раздела:');
        if (name === null || !name.trim()) {
          select.disabled = false;
          select.value = select.dataset.prev || '';
          return;
        }
        const created = await request('/api/categories', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: name.trim() }),
        });
        categoryId = created.id;
      } else {
        categoryId = select.value ? Number(select.value) : null;
      }
      await request(`/api/article/${articleId}/category`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ category_id: categoryId }),
      });
      window.location.reload();
    } catch (err) {
      window.alert(err.message);
      select.disabled = false;
      select.value = select.dataset.prev || '';
    }
  });

  // Редактирование заголовка в собственном модальном окне.
  // Не используем window.prompt: браузер может блокировать такие диалоги,
  // и тогда кнопка «✎» выглядит нерабочей.
  let titleEditor = null;
  let titleEditButton = null;

  const ensureTitleEditor = () => {
    if (titleEditor) return titleEditor;

    const backdrop = document.createElement('div');
    backdrop.className = 'modal-backdrop';
    backdrop.hidden = true;
    backdrop.innerHTML = `
      <div class="modal" role="dialog" aria-modal="true" aria-labelledby="title-editor-heading">
        <h2 id="title-editor-heading">Редактировать заголовок</h2>
        <form class="title-editor-form">
          <label for="title-editor-input">Название статьи или материала</label>
          <input id="title-editor-input" type="text" maxlength="300" required autocomplete="off">
          <p class="modal-error" role="alert" hidden></p>
          <div class="modal-actions">
            <button type="button" class="btn" data-action="cancel">Отмена</button>
            <button type="submit" class="btn btn-primary" data-action="save">Сохранить</button>
          </div>
        </form>
      </div>`;
    document.body.appendChild(backdrop);

    const form = backdrop.querySelector('.title-editor-form');
    const input = backdrop.querySelector('#title-editor-input');
    const error = backdrop.querySelector('.modal-error');
    const saveButton = backdrop.querySelector('[data-action="save"]');
    const cancelButton = backdrop.querySelector('[data-action="cancel"]');

    const close = () => {
      backdrop.hidden = true;
      document.body.classList.remove('modal-open');
      const previous = titleEditButton;
      titleEditButton = null;
      if (previous && document.body.contains(previous)) previous.focus();
    };
    const showError = (message) => {
      error.textContent = message;
      error.hidden = !message;
    };

    titleEditor = { backdrop, form, input, error, saveButton, close, showError };

    cancelButton.addEventListener('click', close);
    backdrop.addEventListener('mousedown', (event) => {
      if (event.target === backdrop) close();
    });
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!titleEditButton) return;
      const articleId = titleEditButton.dataset.id;
      const current = titleEditButton.dataset.title || '';
      const title = input.value.trim();
      if (!title) {
        showError('Название не может быть пустым');
        input.focus();
        return;
      }
      if (title === current) {
        close();
        return;
      }
      showError('');
      saveButton.disabled = true;
      saveButton.textContent = 'Сохранение…';
      try {
        await request(`/api/article/${articleId}/title`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title }),
        });
        close();
        window.location.reload();
      } catch (err) {
        showError(err.message);
        saveButton.disabled = false;
        saveButton.textContent = 'Сохранить';
        input.focus();
      }
    });

    return titleEditor;
  };

  const openTitleEditor = (button) => {
    const editor = ensureTitleEditor();
    titleEditButton = button;
    editor.input.value = button.dataset.title || '';
    editor.showError('');
    editor.saveButton.disabled = false;
    editor.saveButton.textContent = 'Сохранить';
    editor.backdrop.hidden = false;
    document.body.classList.add('modal-open');
    window.requestAnimationFrame(() => {
      editor.input.focus();
      editor.input.select();
    });
  };

  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    if (titleEditor && !titleEditor.backdrop.hidden) {
      event.preventDefault();
      titleEditor.close();
    } else if (activeConfirm) {
      event.preventDefault();
      activeConfirm(false);
    }
  });

  // Переименование раздела, удаление раздела, переименование статьи.
  document.addEventListener('click', async (event) => {
    const renameCategory = event.target.closest('.js-cat-rename');
    if (renameCategory) {
      const id = renameCategory.dataset.id;
      const current = renameCategory.dataset.name || '';
      const name = window.prompt('Новое название раздела:', current);
      if (name === null) return;
      const trimmed = name.trim();
      if (!trimmed || trimmed === current) return;
      try {
        await request(`/api/categories/${id}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: trimmed }),
        });
        window.location.reload();
      } catch (err) {
        window.alert(err.message);
      }
      return;
    }

    const deleteCategory = event.target.closest('.js-cat-delete');
    if (deleteCategory) {
      const id = deleteCategory.dataset.id;
      const name = deleteCategory.dataset.name || '';
      const ok = await askConfirm(
        'Удалить раздел?',
        `Удалить «${name}»? Вложенные подразделы (если есть) тоже будут удалены, а материалы перейдут в «Без раздела».`
      );
      if (!ok) return;
      try {
        await request(`/api/categories/${id}/delete`, { method: 'POST' });
        if (window.location.pathname === '/sections') {
          window.location.reload();
        } else {
          window.location.href = '/';
        }
      } catch (err) {
        window.alert(err.message);
      }
      return;
    }

    const deleteArticle = event.target.closest('.js-article-delete');
    if (deleteArticle) {
      event.preventDefault();
      const id = deleteArticle.dataset.id;
      const title = deleteArticle.dataset.title || '';
      const ok = await askConfirm(
        'Удалить из базы знаний?',
        `Удалить «${title}» из базы знаний? Копия файла и вложения будут удалены. Исходный файл, из которого он импортирован, не затрагивается.`
      );
      if (!ok) return;
      deleteArticle.disabled = true;
      try {
        await request(`/api/article/${id}/delete`, { method: 'POST' });
        if (window.location.pathname.startsWith('/article/')) {
          window.location.href = '/';
        } else {
          window.location.reload();
        }
      } catch (err) {
        deleteArticle.disabled = false;
        window.alert(err.message);
      }
      return;
    }

    const editTitle = event.target.closest('.js-title-edit');
    if (editTitle) {
      event.preventDefault();
      openTitleEditor(editTitle);
      return;
    }
  });

  // Форма добавления ссылки/файла на странице статьи.
  const linkForm = document.getElementById('link-form');
  if (linkForm) {
    const kindSelect = document.getElementById('link-kind');
    const articleField = linkForm.querySelector('.lf-article');
    const urlField = linkForm.querySelector('.lf-url');
    const fileField = linkForm.querySelector('.lf-file');
    const fileInput = document.getElementById('link-file');
    const submitButton = document.getElementById('link-submit');

    const updateKind = () => {
      const kind = kindSelect.value;
      if (articleField) articleField.hidden = kind !== 'article';
      if (urlField) urlField.hidden = kind !== 'video' && kind !== 'web';
      if (fileField) fileField.hidden = kind !== 'file';
    };
    kindSelect.addEventListener('change', updateKind);
    updateKind();

    linkForm.addEventListener('submit', async (event) => {
      if (kindSelect.value !== 'file') return; // обычная отправка формы
      event.preventDefault();

      const file = fileInput && fileInput.files && fileInput.files[0];
      if (!file) {
        window.alert('Выберите файл для загрузки');
        return;
      }
      const titleInput = linkForm.querySelector('input[name="title"]');
      const title = titleInput ? titleInput.value.trim() : '';
      const match = linkForm.action.match(/\/article\/(\d+)\/links/);
      if (!match) return;
      const articleId = match[1];

      const originalText = submitButton.textContent;
      submitButton.disabled = true;
      submitButton.textContent = 'Загрузка…';
      try {
        await request(`/api/article/${articleId}/file-link`, {
          method: 'POST',
          headers: {
            'Content-Type': file.type || 'application/octet-stream',
            'X-Filename': encodeURIComponent(file.name),
            'X-Title': encodeURIComponent(title),
          },
          body: file,
        });
        window.location.href = `/article/${articleId}?msg=${encodeURIComponent('Файл добавлен')}#links`;
      } catch (err) {
        window.alert(err.message);
        submitButton.disabled = false;
        submitButton.textContent = originalText;
      }
    });
  }

  // ---------- Резервная копия: экспорт/импорт с этапами и прогрессом ----------
  const archiveExportBtn = document.getElementById('archive-export-btn');
  const archiveInput = document.getElementById('archive-import-input');
  const archiveImportLabel = document.getElementById('archive-import-label');
  const archiveProgress = document.getElementById('archive-progress');
  const archiveProgressTitle = document.getElementById('archive-progress-title');
  const archiveProgressPercent = document.getElementById('archive-progress-percent');
  const archiveProgressBar = archiveProgress
    ? archiveProgress.querySelector('.archive-progress-bar')
    : null;
  const archiveProgressFill = document.getElementById('archive-progress-fill');
  const archiveProgressDetail = document.getElementById('archive-progress-detail');
  const archiveSteps = document.getElementById('archive-steps');

  const ARCHIVE_STAGES = {
    export: [
      ['prepare', 'Подготовка списка файлов'],
      ['pack', 'Упаковка файлов в архив'],
      ['finalize', 'Завершение архива'],
      ['done', 'Готово'],
    ],
    import: [
      ['upload', 'Загрузка архива'],
      ['validate', 'Проверка архива'],
      ['extract', 'Распаковка и проверка SHA-256'],
      ['build', 'Сборка базы и поискового индекса'],
      ['swap', 'Замена текущей базы'],
      ['done', 'Готово'],
    ],
  };

  let archiveBusy = false;

  const kbUnit = (unit) => (typeof window.KB_T === 'function' ? window.KB_T(unit) : unit);
  const kbWord = (word) => (typeof window.KB_T === 'function' ? window.KB_T(word) : word);
  const formatArchiveBytes = (bytes) => {
    const n = Number(bytes) || 0;
    if (n < 1024) return `${n} ${kbUnit('Б')}`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1).replace('.', ',')} ${kbUnit('КБ')}`;
    if (n < 1024 * 1024 * 1024) {
      return `${(n / (1024 * 1024)).toFixed(1).replace('.', ',')} ${kbUnit('МБ')}`;
    }
    return `${(n / (1024 * 1024 * 1024)).toFixed(2).replace('.', ',')} ${kbUnit('ГБ')}`;
  };

  const archiveSleep = (ms) => new Promise((resolve) => window.setTimeout(resolve, ms));

  const parseJsonText = (text) => {
    try {
      return JSON.parse(text || '{}');
    } catch (_err) {
      return {};
    }
  };

  const setArchiveBusy = (busy) => {
    archiveBusy = busy;
    if (archiveExportBtn) {
      archiveExportBtn.disabled = busy;
      archiveExportBtn.classList.toggle('is-disabled', busy);
      archiveExportBtn.setAttribute('aria-disabled', busy ? 'true' : 'false');
    }
    if (archiveInput) archiveInput.disabled = busy;
    if (archiveImportLabel) archiveImportLabel.classList.toggle('is-disabled', busy);
  };

  const renderArchiveProgress = (type, state) => {
    if (!archiveProgress) return;
    const percent = Math.max(0, Math.min(100, Number(state.percent) || 0));
    const rounded = Math.round(percent);
    archiveProgress.hidden = false;
    archiveProgress.classList.toggle('is-error', state.status === 'error');
    archiveProgress.classList.toggle('is-done', state.status === 'done');
    if (archiveProgressTitle) archiveProgressTitle.textContent = state.title || '';
    if (archiveProgressPercent) archiveProgressPercent.textContent = `${rounded}%`;
    if (archiveProgressFill) archiveProgressFill.style.width = `${percent}%`;
    if (archiveProgressBar) {
      archiveProgressBar.setAttribute('aria-valuenow', String(rounded));
      archiveProgressBar.setAttribute('aria-valuetext', `${rounded}%`);
    }
    if (archiveProgressDetail) archiveProgressDetail.textContent = state.detail || '';

    if (!archiveSteps) return;
    const stages = ARCHIVE_STAGES[type] || [];
    const currentIndex = stages.findIndex(([key]) => key === state.stage);
    archiveSteps.textContent = '';
    stages.forEach(([key, label], index) => {
      const li = document.createElement('li');
      li.textContent = label;
      if (state.status === 'done') {
        li.className = 'is-done';
      } else if (currentIndex >= 0) {
        if (index < currentIndex) {
          li.className = 'is-done';
        } else if (index === currentIndex) {
          li.className = state.status === 'error' ? 'is-error' : 'is-active';
        }
      }
      archiveSteps.appendChild(li);
    });
  };

  const archiveJobDetail = (job) => {
    const parts = [];
    if (job.message) parts.push(job.message);
    if (
      job.processed_bytes !== null &&
      job.processed_bytes !== undefined &&
      job.total_bytes !== null &&
      job.total_bytes !== undefined &&
      Number(job.total_bytes) > 0
    ) {
      parts.push(
        `${formatArchiveBytes(job.processed_bytes)} ${kbWord('из')} ${formatArchiveBytes(job.total_bytes)}`
      );
    }
    return parts.join(' · ');
  };

  const updateExportJobUi = (job) => {
    const isError = job.status === 'error';
    renderArchiveProgress('export', {
      stage: job.stage,
      status: job.status,
      percent: job.status === 'done' ? 100 : job.percent,
      title: isError ? 'Ошибка экспорта' : job.stage_title || 'Экспорт архива',
      detail: isError ? job.error || 'Не удалось экспортировать архив' : archiveJobDetail(job),
    });
  };

  const updateImportJobUi = (job) => {
    const isError = job.status === 'error';
    const raw = Math.max(0, Math.min(100, Number(job.percent) || 0));
    const overall = job.status === 'done' ? 100 : 10 + raw * 0.9;
    renderArchiveProgress('import', {
      stage: job.stage,
      status: job.status,
      percent: overall,
      title: isError ? 'Ошибка импорта' : job.stage_title || 'Импорт архива',
      detail: isError ? job.error || 'Не удалось импортировать архив' : archiveJobDetail(job),
    });
  };

  const pollArchiveJob = async (jobId, onUpdate) => {
    for (;;) {
      await archiveSleep(250);
      const response = await fetch(`/api/archive/jobs/${jobId}`, { cache: 'no-store' });
      const data = await parseJson(response);
      if (!response.ok) {
        throw new Error(data.error || 'Не удалось получить статус задачи');
      }
      onUpdate(data);
      if (data.status === 'done') return data;
      if (data.status === 'error') {
        throw new Error(data.error || 'Операция не выполнена');
      }
    }
  };

  if (archiveExportBtn) {
    archiveExportBtn.addEventListener('click', async (event) => {
      event.preventDefault();
      if (archiveBusy) return;
      setArchiveBusy(true);
      let lastStage = 'prepare';
      let lastPercent = 0;
      renderArchiveProgress('export', {
        stage: 'prepare',
        status: 'running',
        percent: 0,
        title: 'Подготовка списка файлов',
        detail: 'Запуск экспорта…',
      });
      try {
        const response = await fetch('/api/archive/export/start', { method: 'POST' });
        const data = await parseJson(response);
        if (!response.ok || data.ok === false) {
          throw new Error(data.error || 'Не удалось запустить экспорт');
        }
        const job = await pollArchiveJob(data.job_id, (update) => {
          lastStage = update.stage || lastStage;
          lastPercent = Number(update.percent) || 0;
          updateExportJobUi(update);
        });
        const filename = job.filename || 'kb-archive.zip';
        const link = document.createElement('a');
        link.href = job.download_url;
        link.download = filename;
        document.body.appendChild(link);
        link.click();
        link.remove();
        renderArchiveProgress('export', {
          stage: 'done',
          status: 'done',
          percent: 100,
          title: 'Архив готов',
          detail: `${filename}${job.size ? ` · ${formatArchiveBytes(job.size)}` : ''} — скачивание началось`,
        });
      } catch (err) {
        renderArchiveProgress('export', {
          stage: lastStage,
          status: 'error',
          percent: lastPercent,
          title: 'Ошибка экспорта',
          detail: err.message,
        });
      } finally {
        setArchiveBusy(false);
      }
    });
  }

  const uploadArchiveFile = (file, onProgress) =>
    new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', '/api/archive/import/start');
      xhr.setRequestHeader('Content-Type', 'application/zip');
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && event.total > 0) {
          onProgress(event.loaded, event.total);
        }
      };
      xhr.onerror = () => reject(new Error('Не удалось загрузить архив на сервер'));
      xhr.onload = () => {
        const data = parseJsonText(xhr.responseText);
        if (xhr.status >= 200 && xhr.status < 300 && data.ok) {
          resolve(data);
        } else {
          reject(new Error(data.error || `Не удалось загрузить архив (код ${xhr.status})`));
        }
      };
      xhr.send(file);
    });

  if (archiveInput) {
    archiveInput.addEventListener('change', async () => {
      const file = archiveInput.files && archiveInput.files[0];
      archiveInput.value = '';
      if (!file || archiveBusy) return;

      const ok = await askConfirm(
        'Импортировать архив?',
        'Текущая база знаний будет полностью заменена содержимым архива: разделы, подразделы, материалы, теги, ссылки, вложения и файлы. Это действие нельзя отменить.',
        'Импортировать'
      );
      if (!ok) return;

      setArchiveBusy(true);
      let lastStage = 'upload';
      let lastPercent = 0;
      renderArchiveProgress('import', {
        stage: 'upload',
        status: 'running',
        percent: 0,
        title: 'Загрузка архива',
        detail: `${file.name} · 0%`,
      });
      try {
        const uploadResult = await uploadArchiveFile(file, (loaded, total) => {
          const percent = 10 * (loaded / total);
          lastPercent = percent;
          renderArchiveProgress('import', {
            stage: 'upload',
            status: 'running',
            percent,
            title: 'Загрузка архива',
            detail: `${formatArchiveBytes(loaded)} ${kbWord('из')} ${formatArchiveBytes(total)}`,
          });
        });
        renderArchiveProgress('import', {
          stage: 'upload',
          status: 'running',
          percent: 10,
          title: 'Загрузка архива',
          detail: 'Файл загружен, начинается обработка…',
        });
        const job = await pollArchiveJob(uploadResult.job_id, (update) => {
          lastStage = update.stage || lastStage;
          lastPercent =
            update.status === 'done' ? 100 : 10 + (Number(update.percent) || 0) * 0.9;
          updateImportJobUi(update);
        });
        const result = job.result || {};
        const message =
          result.articles !== undefined && result.categories !== undefined
            ? `База импортирована: материалов ${result.articles}, разделов ${result.categories}.`
            : 'База импортирована из архива.';
        renderArchiveProgress('import', {
          stage: 'done',
          status: 'done',
          percent: 100,
          title: 'Готово',
          detail: message,
        });
        window.location.href = `/sections?msg=${encodeURIComponent(message)}`;
      } catch (err) {
        renderArchiveProgress('import', {
          stage: lastStage,
          status: 'error',
          percent: lastPercent,
          title: 'Ошибка импорта',
          detail: err.message,
        });
      } finally {
        setArchiveBusy(false);
      }
    });
  }

  // Прикрепление файлов к статье (блок «Прикреплённые файлы» сверху страницы).
  const attachmentInput = document.getElementById('attachment-file-input');
  if (attachmentInput) {
    attachmentInput.addEventListener('change', async () => {
      const files = Array.from(attachmentInput.files || []);
      attachmentInput.value = '';
      if (!files.length) return;
      const articleId = attachmentInput.dataset.articleId;
      const status = document.getElementById('attachment-status');
      const addLabel = document.getElementById('attachment-add-label');
      if (status) {
        status.hidden = false;
        status.classList.remove('is-error');
        status.textContent = `Загрузка файлов: 0 из ${files.length}…`;
      }
      if (addLabel) addLabel.classList.add('is-loading');

      let uploaded = 0;
      let failed = 0;
      let firstError = '';
      for (let index = 0; index < files.length; index += 1) {
        const file = files[index];
        if (status) {
          status.textContent = `Загрузка файлов: ${index + 1} из ${files.length} — ${file.name}`;
        }
        try {
          await request(`/api/article/${articleId}/file-link`, {
            method: 'POST',
            headers: {
              'Content-Type': file.type || 'application/octet-stream',
              'X-Filename': encodeURIComponent(file.name),
              'X-Title': encodeURIComponent(file.name),
            },
            body: file,
          });
          uploaded += 1;
        } catch (err) {
          failed += 1;
          if (!firstError) firstError = `${file.name}: ${err.message}`;
        }
      }

      if (uploaded > 0) {
        let message = `Прикреплено файлов: ${uploaded}`;
        if (failed > 0) message += `, ошибок: ${failed}`;
        window.location.href = `/article/${articleId}?msg=${encodeURIComponent(message)}#attachments`;
        return;
      }
      if (status) {
        status.hidden = false;
        status.classList.add('is-error');
        status.textContent = firstError || 'Не удалось прикрепить файлы';
      }
      if (addLabel) addLabel.classList.remove('is-loading');
    });
  }

  // Страница массового добавления HTML/PDF/изображений.
  const dropzone = document.getElementById('dropzone');
  const htmlInput = document.getElementById('html-files');
  const resultsBox = document.getElementById('upload-results');
  const uploadCategory = document.getElementById('upload-category');
  const uploadTags = document.getElementById('upload-tags');

  if (dropzone && htmlInput && resultsBox) {
    let busy = false;

    const isImportFile = (file) =>
      /\.(html?|pdf|jpe?g|png)$/i.test(file.name) ||
      file.type === 'text/html' ||
      file.type === 'application/pdf' ||
      file.type === 'image/jpeg' ||
      file.type === 'image/png';

    const addRow = (className, text) => {
      const row = document.createElement('div');
      row.className = `upload-result ${className}`;
      row.textContent = text;
      resultsBox.appendChild(row);
      return row;
    };

    const uploadFiles = async (files) => {
      if (busy) return;
      const list = Array.from(files || []).filter(isImportFile);
      if (!list.length) {
        addRow('upload-err', 'Выберите HTML-, PDF- или изображение (.html, .htm, .pdf, .jpg, .jpeg, .png)');
        return;
      }
      busy = true;
      dropzone.classList.add('uploading');
      const categoryId = uploadCategory ? uploadCategory.value.trim() : '';
      const tagsValue = uploadTags ? uploadTags.value.trim() : '';
      try {
        for (const file of list) {
          const row = addRow('upload-pending', `Загрузка: ${file.name}…`);
          try {
            const headers = {
              'Content-Type': 'application/octet-stream',
              'X-Filename': encodeURIComponent(file.name),
              'X-File-Mtime': String(Math.round(file.lastModified || Date.now())),
            };
            if (categoryId) headers['X-Category-Id'] = categoryId;
            if (tagsValue) headers['X-Tags'] = encodeURIComponent(tagsValue);
            const response = await fetch('/api/import', {
              method: 'POST',
              headers,
              body: file,
            });
            const data = await parseJson(response);
            if (!response.ok || !data.id) {
              throw new Error(data.error || 'Ошибка импорта');
            }
            const duplicate = data.status === 'duplicate';
            row.className = `upload-result ${duplicate ? 'upload-dup' : 'upload-ok'}`;
            row.textContent = '';

            const mark = document.createElement('span');
            mark.textContent = duplicate ? '↺' : '✓';
            row.appendChild(mark);

            const link = document.createElement('a');
            link.href = `/article/${data.id}`;
            link.textContent = data.title || file.name;
            row.appendChild(link);

            const note = document.createElement('span');
            note.className = 'muted';
            note.textContent = duplicate
              ? `— уже в базе (${file.name})`
              : `— добавлено (${file.name})`;
            row.appendChild(note);
          } catch (err) {
            row.className = 'upload-result upload-err';
            row.textContent = `✕ ${file.name} — ${err.message}`;
          }
        }
      } finally {
        busy = false;
        dropzone.classList.remove('uploading');
      }
    };

    dropzone.addEventListener('click', () => htmlInput.click());
    dropzone.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        htmlInput.click();
      }
    });
    htmlInput.addEventListener('change', () => {
      uploadFiles(htmlInput.files);
      htmlInput.value = '';
    });

    ['dragenter', 'dragover'].forEach((name) => {
      dropzone.addEventListener(name, (event) => {
        event.preventDefault();
        event.stopPropagation();
        dropzone.classList.add('dragover');
      });
    });
    ['dragleave', 'drop'].forEach((name) => {
      dropzone.addEventListener(name, (event) => {
        event.preventDefault();
        event.stopPropagation();
        dropzone.classList.remove('dragover');
      });
    });
    dropzone.addEventListener('drop', (event) => {
      uploadFiles(event.dataTransfer ? event.dataTransfer.files : []);
    });
  }
})();
