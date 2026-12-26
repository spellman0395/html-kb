"""Локализация интерфейса: русский (по умолчанию) и английский.

Перевод применяется к готовому HTML в ``HTMLTranslator`` (текстовые узлы и
пользовательские атрибуты), а также отдаётся в браузер как ``/i18n.js`` для
динамически создаваемых элементов и сообщений JavaScript.
"""
from __future__ import annotations

import html
import json
import re
from html.parser import HTMLParser

from . import settings

SUPPORTED = ("ru", "en")


def current_lang() -> str:
    try:
        lang = settings.current_language()
    except Exception:
        lang = settings.DEFAULT_LANGUAGE
    return lang if lang in SUPPORTED else settings.DEFAULT_LANGUAGE


from .i18n_catalog import EN, RULES


def _compiled_rules() -> list[tuple[re.Pattern[str], str]]:
    return [(re.compile(pattern), repl) for pattern, repl in RULES]


def translate_text(text: str, lang: str | None = None) -> str:
    if text is None:
        return text
    if (lang or current_lang()) != "en":
        return text
    s = str(text)
    if not s.strip():
        return s
    match = re.match(r"^(\s*)(.*?)(\s*)$", s, re.S)
    if not match:
        return s
    lead, core, trail = match.groups()
    if not core:
        return s
    if core in EN:
        return lead + EN[core] + trail
    for pattern, repl in _compiled_rules():
        if pattern.fullmatch(core):
            return lead + pattern.sub(repl, core) + trail
    return s


def tr(text: str, lang: str | None = None) -> str:
    return translate_text(text, lang)


_ATTR_NAMES = ("placeholder", "title", "aria-label", "alt", "data-confirm", "data-placeholder")
_ATTR_RE = re.compile(
    r"""(\s(?:placeholder|title|aria-label|alt|data-confirm|data-placeholder)\s*=\s*)(["'])(.*?)\2""",
    re.S | re.I,
)


def _translate_tag(raw_tag: str, lang: str) -> str:
    def repl_attr(match: re.Match[str]) -> str:
        prefix, quote, value = match.groups()
        raw_value = html.unescape(value)
        translated = translate_text(raw_value, lang)
        if translated == raw_value:
            return match.group(0)
        escaped = html.escape(translated, quote=True)
        return f"{prefix}{quote}{escaped}{quote}"

    return _ATTR_RE.sub(repl_attr, raw_tag)


class _HTMLTranslator(HTMLParser):
    def __init__(self, lang: str) -> None:
        super().__init__(convert_charrefs=False)
        self.lang = lang
        self.parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        raw = self.get_starttag_text() or f"<{tag}>"
        if tag.lower() in ("script", "style"):
            self.skip_depth += 1
            self.parts.append(raw)
        else:
            self.parts.append(_translate_tag(raw, self.lang))

    def handle_startendtag(self, tag, attrs):
        raw = self.get_starttag_text() or f"<{tag}/>"
        if tag.lower() in ("script", "style"):
            self.parts.append(raw)
        else:
            self.parts.append(_translate_tag(raw, self.lang))

    def handle_endtag(self, tag):
        if tag.lower() in ("script", "style") and self.skip_depth > 0:
            self.skip_depth -= 1
        self.parts.append(f"</{tag}>")

    def handle_data(self, data):
        if self.skip_depth > 0:
            self.parts.append(data)
        else:
            self.parts.append(translate_text(data, self.lang))

    def handle_entityref(self, name):
        self.parts.append(f"&{name};")

    def handle_charref(self, name):
        self.parts.append(f"&#{name};")

    def handle_comment(self, data):
        self.parts.append(f"<!--{data}-->")

    def handle_decl(self, decl):
        self.parts.append(f"<!{decl}>")

    def handle_pi(self, data):
        self.parts.append(f"<?{data}>")

    def unknown_decl(self, data):
        self.parts.append(f"<![{data}]>")


def localize_html(html_text: str, lang: str | None = None) -> str:
    lang = lang or current_lang()
    if lang != "en":
        return html_text
    parser = _HTMLTranslator(lang)
    parser.feed(html_text)
    parser.close()
    result = "".join(parser.parts)
    result = re.sub(r'(<html\b[^>]*\blang=")ru(")', r"\1en\2", result, count=1)
    if "</body>" in result and 'src="/i18n.js"' not in result:
        idx = result.rfind("</body>")
        result = result[:idx] + '<script src="/i18n.js"></script>\n' + result[idx:]
    return result


def _js_replacement(repl: str) -> str:
    return re.sub(r"\\(\d+)", r"$\1", repl)


def js_bundle(lang: str | None = None) -> str:
    lang = lang or current_lang()
    exact_json = json.dumps(EN if lang == "en" else {}, ensure_ascii=False)
    exact_json = exact_json.replace("</", "<\\/")
    rules_js = []
    if lang == "en":
        for pattern, repl in RULES:
            rules_js.append(
                "[new RegExp("
                + json.dumps(pattern, ensure_ascii=False).replace("</", "<\\/")
                + "), "
                + json.dumps(_js_replacement(repl), ensure_ascii=False).replace("</", "<\\/")
                + "]"
            )
    rules_js_text = ",\n    ".join(rules_js)
    return f"""(function () {{
  'use strict';
  var LANG = {json.dumps(lang)};
  window.KB_LANG = LANG;
  var EXACT = {exact_json};
  var RULES = [
    {rules_js_text}
  ];
  function translateText(text) {{
    if (text === null || text === undefined) return text;
    var s = String(text);
    if (LANG !== 'en' || !s.trim()) return s;
    var lead = (s.match(/^\\s*/) || [''])[0];
    var trail = (s.match(/\\s*$/) || [''])[0];
    var core = s.slice(lead.length, s.length - trail.length);
    if (Object.prototype.hasOwnProperty.call(EXACT, core)) {{
      return lead + EXACT[core] + trail;
    }}
    for (var i = 0; i < RULES.length; i++) {{
      var re = RULES[i][0];
      if (re.test(core)) {{
        return lead + core.replace(re, RULES[i][1]) + trail;
      }}
    }}
    return s;
  }}
  window.KB_T = function (text) {{ return translateText(text); }};
  if (LANG !== 'en') return;
  var ATTRS = ['placeholder', 'title', 'aria-label', 'alt', 'data-confirm', 'data-placeholder'];
  var SKIP = {{ SCRIPT: true, STYLE: true, NOSCRIPT: true }};
  function skipElement(el) {{
    if (!el || el.nodeType !== 1) return false;
    if (el.hasAttribute && el.hasAttribute('data-no-i18n')) return true;
    return !!(el.closest && el.closest('[data-no-i18n]'));
  }}
  function translateAttrs(el) {{
    if (!el || !el.getAttribute || skipElement(el)) return;
    for (var i = 0; i < ATTRS.length; i++) {{
      var attr = ATTRS[i];
      var val = el.getAttribute(attr);
      if (val) {{
        var tv = translateText(val);
        if (tv !== val) el.setAttribute(attr, tv);
      }}
    }}
  }}
  function translateDom(root) {{
    if (!root) return;
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {{
      acceptNode: function (node) {{
        var parent = node.parentElement;
        if (!parent || SKIP[parent.tagName]) return NodeFilter.FILTER_REJECT;
        if (skipElement(parent)) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      }}
    }});
    var nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    for (var i = 0; i < nodes.length; i++) {{
      var node = nodes[i];
      var value = node.nodeValue;
      var tv = translateText(value);
      if (tv !== value) node.nodeValue = tv;
    }}
    if (root.nodeType === 1) translateAttrs(root);
    if (root.querySelectorAll) {{
      var attrSelector = '[placeholder],[title],[aria-label],[alt],[data-confirm],[data-placeholder]';
      var els = root.querySelectorAll(attrSelector);
      for (var j = 0; j < els.length; j++) translateAttrs(els[j]);
    }}
  }}
  window.KB_TRANSLATE_DOM = translateDom;
  if (typeof window.confirm === 'function') {{
    var nativeConfirm = window.confirm.bind(window);
    window.confirm = function (message) {{
      return nativeConfirm(translateText(String(message)));
    }};
  }}
  if (typeof window.prompt === 'function') {{
    var nativePrompt = window.prompt.bind(window);
    window.prompt = function (message, defaultValue) {{
      return nativePrompt(translateText(String(message)), defaultValue);
    }};
  }}
  if (typeof window.alert === 'function') {{
    var nativeAlert = window.alert.bind(window);
    window.alert = function (message) {{
      return nativeAlert(translateText(String(message)));
    }};
  }}
  var scheduled = false;
  function scheduleTranslate() {{
    if (scheduled) return;
    scheduled = true;
    var run = function () {{
      scheduled = false;
      if (document.body) translateDom(document.body);
    }};
    if (window.requestAnimationFrame) window.requestAnimationFrame(run);
    else window.setTimeout(run, 16);
  }}
  function start() {{
    if (document.body) translateDom(document.body);
    var observer = new MutationObserver(scheduleTranslate);
    observer.observe(document.documentElement, {{
      childList: true,
      subtree: true,
      characterData: true,
      attributes: true,
      attributeFilter: ATTRS
    }});
  }}
  if (document.readyState === 'loading') {{
    document.addEventListener('DOMContentLoaded', start);
  }} else {{
    start();
  }}
}})();
"""
