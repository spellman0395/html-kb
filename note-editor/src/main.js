import { createApp } from 'vue'
import NoteEditor from './NoteEditor.vue'
import './note-editor.css'

const configEl = document.getElementById('note-editor-config')
let config = {}
try {
  config = JSON.parse(configEl ? configEl.textContent || '{}' : '{}')
} catch (_err) {
  config = {}
}

createApp(NoteEditor, { config }).mount('#note-editor-app')
