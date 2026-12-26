<template>
  <div class="note-editor-shell">
    <header class="note-topbar">
      <div class="note-topbar-left">
        <a class="note-back" :href="cancelUrl">← {{ backLabel }}</a>
      </div>
      <div class="note-topbar-status" :class="statusKind ? `is-${statusKind}` : ''">
        {{ statusText }}
      </div>
      <div class="note-topbar-actions">
        <a v-if="articleUrl" class="note-btn note-btn-light" :href="articleUrl">Открыть статью</a>
        <button
          type="button"
          class="note-btn note-btn-primary"
          :disabled="saving"
          @click="save()"
        >
          {{ saving ? 'Сохранение…' : 'Сохранить' }}
        </button>
      </div>
    </header>

    <section class="note-meta">
      <input
        ref="titleInput"
        v-model="title"
        class="note-title-input"
        type="text"
        maxlength="300"
        placeholder="Название заметки"
        aria-label="Название заметки"
        @input="markDirty"
      />
      <div class="note-meta-row">
        <label class="note-field note-field-category">
          <span>Раздел</span>
          <select :value="categoryId === null ? '' : String(categoryId)" @change="onCategoryChange">
            <option value="">Без раздела</option>
            <template v-for="top in topCategories" :key="top.id">
              <optgroup v-if="childrenByParent[top.id]?.length" :label="top.name">
                <option :value="String(top.id)">{{ top.name }}</option>
                <option
                  v-for="child in childrenByParent[top.id]"
                  :key="child.id"
                  :value="String(child.id)"
                >
                  {{ top.name }} / {{ child.name }}
                </option>
              </optgroup>
              <option v-else :value="String(top.id)">{{ top.name }}</option>
            </template>
          </select>
        </label>
        <label class="note-field note-field-tags">
          <span>Теги <small>через запятую</small></span>
          <input
            v-model="tags"
            type="text"
            placeholder="например: linux, сети, howto"
            aria-label="Теги заметки"
            @input="markDirty"
          />
        </label>
      </div>
    </section>

    <div class="note-editor-wrap">
      <UmoEditor
        ref="editorRef"
        v-bind="editorOptions"
        @created="onEditorCreated"
        @changed="onEditorChanged"
      />
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { UmoEditor } from '@umoteam/editor'

const props = defineProps({
  config: {
    type: Object,
    default: () => ({}),
  },
})

const config = props.config || {}
const title = ref(String(config.title || ''))
const tags = ref(String(config.tags || ''))
const categoryId = ref(
  config.categoryId === null || config.categoryId === undefined || config.categoryId === ''
    ? null
    : Number(config.categoryId)
)
const savedId = ref(config.noteId ? Number(config.noteId) : null)
const saving = ref(false)
const dirty = ref(false)
const savedNotice = ref('')
const errorText = ref('')
const editorAvailable = ref(false)
const titleInput = ref(null)
const editorRef = ref(null)
let savedNoticeTimer = null
let ignoreChangesUntil = 0
let umoMarkingSaved = false

const categories = Array.isArray(config.categories) ? config.categories : []
const topCategories = computed(() => categories.filter((c) => c.parent_id === null || c.parent_id === undefined))
const childrenByParent = computed(() => {
  const map = {}
  for (const category of categories) {
    if (category.parent_id !== null && category.parent_id !== undefined) {
      const key = String(category.parent_id)
      if (!map[key]) map[key] = []
      map[key].push(category)
    }
  }
  return map
})

const articleUrl = computed(() => (savedId.value ? `/article/${savedId.value}` : ''))
const cancelUrl = computed(() => {
  if (savedId.value) return `/article/${savedId.value}`
  return config.cancelUrl || '/'
})
const backLabel = computed(() => (savedId.value || config.mode === 'edit' ? 'К статье' : 'К базе знаний'))
const statusText = computed(() => {
  if (saving.value) return 'Сохранение…'
  if (errorText.value) return errorText.value
  if (dirty.value) return 'Есть несохранённые изменения'
  return savedNotice.value
})
const statusKind = computed(() => {
  if (errorText.value) return 'error'
  if (saving.value || dirty.value) return 'pending'
  if (savedNotice.value) return 'ok'
  return ''
})

const markDirty = () => {
  dirty.value = true
  errorText.value = ''
  savedNotice.value = ''
}

const onCategoryChange = (event) => {
  categoryId.value = event.target.value ? Number(event.target.value) : null
  markDirty()
}

const randomId = () => {
  if (window.crypto && typeof window.crypto.randomUUID === 'function') {
    return window.crypto.randomUUID()
  }
  return `id-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}

const blobToDataUrl = (blob) =>
  new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(new Error('Не удалось прочитать файл'))
    reader.readAsDataURL(blob)
  })

const handleFileUpload = async (file) => {
  const raw = file && file.file instanceof Blob ? file.file : file
  if (raw instanceof Blob) {
    if (raw.size > 15 * 1024 * 1024) {
      throw new Error('Файл больше 15 МБ — уменьшите его перед вставкой в заметку')
    }
    const url = await blobToDataUrl(raw)
    return {
      id: randomId(),
      url,
      name: raw.name || (file && file.name) || 'file',
      type: raw.type || (file && file.type) || 'application/octet-stream',
      size: raw.size || 0,
    }
  }
  if (file && typeof file.url === 'string') {
    return {
      id: randomId(),
      url: file.url,
      name: file.name || 'file',
      type: file.type || 'application/octet-stream',
      size: file.size || 0,
    }
  }
  throw new Error('Не удалось загрузить файл')
}

const handleFileDelete = () => {}

const onEditorCreated = () => {
  editorAvailable.value = true
  ignoreChangesUntil = Date.now() + 900
}

const onEditorChanged = () => {
  if (saving.value) return
  if (Date.now() <= ignoreChangesUntil) return
  markDirty()
}

const getEditorPayload = () => {
  const editor = editorRef.value
  if (!editor) return { html: '', vanilla: '' }
  let html = ''
  let vanilla = ''
  try {
    if (typeof editor.getHTML === 'function') html = editor.getHTML() || ''
    else if (typeof editor.getContent === 'function') html = editor.getContent('html') || ''
  } catch (_err) {
    html = ''
  }
  try {
    if (typeof editor.getVanillaHTML === 'function') vanilla = editor.getVanillaHTML() || ''
  } catch (_err) {
    vanilla = ''
  }
  if (!vanilla) vanilla = html
  if (!html) html = vanilla
  return { html, vanilla }
}

const markUmoSaved = async () => {
  const editor = editorRef.value
  if (!editor || typeof editor.saveContent !== 'function') return
  umoMarkingSaved = true
  try {
    await editor.saveContent(false)
  } catch (_err) {
    // Внутренняя отметка Umo не критична: заметка уже сохранена на сервере.
  } finally {
    umoMarkingSaved = false
  }
}

const save = async (options = {}) => {
  const fromUmo = Boolean(options.fromUmo)
  if (saving.value) return false
  const cleanTitle = title.value.trim()
  errorText.value = ''
  savedNotice.value = ''
  if (!cleanTitle) {
    errorText.value = 'Введите название заметки'
    if (titleInput.value) titleInput.value.focus()
    return false
  }
  if (!editorAvailable.value || !editorRef.value) {
    errorText.value = 'Редактор ещё загружается, попробуйте через секунду'
    return false
  }
  const { html, vanilla } = getEditorPayload()
  const payload = {
    title: cleanTitle,
    content_html: html,
    vanilla_html: vanilla,
    category_id: categoryId.value === null ? null : Number(categoryId.value),
    tags: tags.value,
  }
  saving.value = true
  try {
    const url = savedId.value ? `/api/note/${savedId.value}` : '/api/notes'
    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    let data = {}
    try {
      data = await response.json()
    } catch (_err) {
      data = {}
    }
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || 'Не удалось сохранить заметку')
    }
    const wasNew = !savedId.value
    savedId.value = Number(data.id)
    if (wasNew && window.location.pathname === '/note/new') {
      window.history.replaceState(null, '', `/note/${savedId.value}/edit`)
    }
    // Сообщаем Umo Editor, что документ сохранён: это сбрасывает его
    // внутренний признак несохранённых изменений и beforeunload-предупреждение.
    if (!fromUmo) {
      await markUmoSaved()
    }
    document.title = `${cleanTitle} — Заметка`;
    dirty.value = false
    savedNotice.value = 'Сохранено'
    if (savedNoticeTimer) window.clearTimeout(savedNoticeTimer)
    savedNoticeTimer = window.setTimeout(() => {
      if (savedNotice.value === 'Сохранено') savedNotice.value = ''
    }, 3000)
    return true
  } catch (err) {
    errorText.value = err.message || 'Не удалось сохранить заметку'
    return false
  } finally {
    saving.value = false
  }
}

const editorOptions = reactive({
  editorKey: `kb-note-${config.noteId || 'new'}`,
  locale: 'en-US',
  theme: 'light',
  skin: 'default',
  height: '100%',
  cdnUrl: '/static/umo/external',
  shareUrl: window.location.origin,
  page: {
    layouts: ['web', 'page'],
  },
  document: {
    title: String(config.title || 'Заметка'),
    content: String(config.content || '<p></p>'),
    autofocus: true,
    enableMarkdown: true,
    placeholder: 'Начните писать заметку…',
  },
  file: {
    maxSize: 15 * 1024 * 1024,
  },
  user: {
    id: 'local-user',
    label: 'Локальный пользователь',
    avatar: '',
  },
  async onSave() {
    if (umoMarkingSaved) return true
    const ok = await save({ fromUmo: true })
    if (!ok) throw new Error(errorText.value || 'Не удалось сохранить заметку')
    return true
  },
  async onFileUpload(file) {
    return await handleFileUpload(file)
  },
  onFileDelete: handleFileDelete,
})

const onBeforeUnload = (event) => {
  if (dirty.value && !saving.value) {
    event.preventDefault()
    event.returnValue = ''
  }
}

watch(dirty, (isDirty) => {
  if (typeof window === 'undefined') return
  if (isDirty) {
    window.addEventListener('beforeunload', onBeforeUnload)
  } else {
    window.removeEventListener('beforeunload', onBeforeUnload)
  }
})

onMounted(() => {
  if (dirty.value) window.addEventListener('beforeunload', onBeforeUnload)
})

onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', onBeforeUnload)
  if (savedNoticeTimer) window.clearTimeout(savedNoticeTimer)
})
</script>
