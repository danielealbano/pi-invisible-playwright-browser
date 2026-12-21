from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from .errors import ErrorCode, ServerError

_JS_SELECTOR_HELPERS = r"""
  const SELECTOR = 'a[href], button, input, select, textarea, ' +
    '[role=button], [role=link], [role=checkbox], [role=radio], [role=tab], ' +
    '[role=menuitem], [role=combobox], [role=textbox], [role=searchbox], ' +
    '[role=option], [contenteditable=true], [tabindex], [onclick], summary';
  function shadowRootOf(el) {
    if (el.shadowRoot) return el.shadowRoot;
    if (el.__piClosedShadowRoot) return el.__piClosedShadowRoot;
    return null;
  }
  const piercedRootsCache = new WeakMap();
  function piercedRoots(root) {
    const cached = piercedRootsCache.get(root);
    if (cached) return cached;
    const roots = [root];
    const stack = [root];
    while (stack.length > 0) {
      const current = stack.pop();
      for (const e of current.querySelectorAll('*')) {
        if (e.shadowRoot && !roots.includes(e.shadowRoot)) {
          roots.push(e.shadowRoot);
          stack.push(e.shadowRoot);
        }
      }
    }
    piercedRootsCache.set(root, roots);
    return roots;
  }
  function piercedSet(host, sel) {
    const found = new Set();
    for (const root of piercedRoots(host)) {
      try { for (const e of root.querySelectorAll(sel)) found.add(e); } catch (err) {}
    }
    return found;
  }
  function cssq(s) {
    return (window.CSS && CSS.escape) ? CSS.escape(s) : s.replace(/[^\w-]/g, '\\$&');
  }
  function attr(s) { return String(s).replace(/\\/g, '\\\\').replace(/'/g, "\\'"); }
  function cssPath(el, root) {
    const parts = [];
    let node = el;
    while (node && node !== root && node.nodeType === 1) {
      const tag = node.tagName.toLowerCase();
      const parent = (node.parentNode && node.parentNode.children) ? node.parentNode : null;
      let nth = 1, total = 1;
      if (parent) {
        total = 0;
        for (const child of parent.children) {
          if (child.tagName === node.tagName) {
            total++;
            if (child === node) nth = total;
          }
        }
      }
      parts.unshift(total > 1 ? tag + ':nth-of-type(' + nth + ')' : tag);
      node = parent;
    }
    return parts.join(' > ');
  }
  function baseSelector(el) {
    if (el.id) return '#' + cssq(el.id);
    if (el.name) return el.tagName.toLowerCase() + "[name='" + attr(el.name) + "']";
    const testid = el.getAttribute ? el.getAttribute('data-testid') : null;
    if (testid) return "[data-testid='" + attr(testid) + "']";
    const datatest = el.getAttribute ? el.getAttribute('data-test') : null;
    if (datatest) return "[data-test='" + attr(datatest) + "']";
    const al = el.getAttribute ? el.getAttribute('aria-label') : null;
    if (al) return "[aria-label='" + attr(al) + "']";
    if (el.tagName === 'A') {
      const href = el.getAttribute('href');
      if (href) return "a[href='" + attr(href) + "']";
    }
    return null;
  }
  function selectorFor(el) {
    const root = el.getRootNode ? el.getRootNode() : document;
    const shadowRoot = (root && root !== document && root.host) ? root : null;
    if (shadowRoot && shadowRoot.mode === 'closed') return null;
    let hostPrefix = '';
    let searchRoot = document;
    let pathRoot = document;
    if (shadowRoot) {
      const hostSel = selectorFor(shadowRoot.host);
      if (!hostSel) return null;
      hostPrefix = hostSel + ' >> ';
      searchRoot = shadowRoot;
      pathRoot = shadowRoot;
    }
    const base = baseSelector(el);
    if (base) {
      const set = piercedSet(searchRoot, base);
      if (set.size === 1 && set.has(el)) return hostPrefix + base;
    }
    const path = cssPath(el, pathRoot);
    if (!path) return null;
    const pathSet = piercedSet(searchRoot, path);
    if (pathSet.size === 1 && pathSet.has(el)) return hostPrefix + path;
    return null;
  }
"""

SELECTOR_OF_ELEMENT_JS = "(el) => {" + _JS_SELECTOR_HELPERS + "  return selectorFor(el);\n}"

CLOSED_SHADOW_CAPTURE_INIT_SCRIPT = r"""
(() => {
  const original = Element.prototype.attachShadow;
  Element.prototype.attachShadow = function(init) {
    const root = original.call(this, init);
    if (init && init.mode === 'closed') {
      try {
        Object.defineProperty(this, '__piClosedShadowRoot', {
          value: root,
          configurable: true
        });
      } catch (err) {}
    }
    return root;
  };
})();
"""

SNAPSHOT_JS = (
    "() => {"
    + _JS_SELECTOR_HELPERS
    + r"""
  let unmeasurable = 0;
  function finiteRect(r) {
    return r && [r.left, r.top, r.right, r.bottom, r.width, r.height]
      .every((value) => typeof value === 'number' && Number.isFinite(value));
  }
  function shown(el) {
    let r;
    try { r = el.getBoundingClientRect(); } catch (err) { unmeasurable++; return false; }
    if (!finiteRect(r)) { unmeasurable++; return false; }
    if (r.width <= 0 || r.height <= 0) return false;
    let s;
    try { s = getComputedStyle(el); } catch (err) { unmeasurable++; return false; }
    if (s.visibility === 'hidden' || s.display === 'none') return false;
    if (el.disabled === true) return false;
    const control = /^(input|select|textarea|button)$/.test(el.tagName.toLowerCase());
    if (!control) {
      if (s.clipPath && /inset\(\s*(?:50|100)%/.test(s.clipPath)) return false;
      if (s.clip && /rect\(\s*0(?:px)?[,\s]/.test(s.clip)) return false;
      if (r.width <= 1 && r.height <= 1 && s.overflow === 'hidden') return false;
    }
    if (r.right <= 0 || r.bottom <= 0) return false;
    return true;
  }
  function everyControl() {
    const found = [];
    function visit(root) {
      for (const e of root.querySelectorAll(SELECTOR)) found.push(e);
      for (const e of root.querySelectorAll('*')) {
        const sr = shadowRootOf(e);
        if (sr) visit(sr);
      }
    }
    visit(document);
    return found;
  }
  const seen = new Set();
  const out = [];
  for (const el of everyControl()) {
    try {
      if (seen.has(el)) continue;
      seen.add(el);
      if (!shown(el)) continue;
      const r = el.getBoundingClientRect();
      if (!finiteRect(r)) { unmeasurable++; continue; }
      const tag = el.tagName.toLowerCase();
      const isSelect = tag === 'select';
      const isBox = el.type === 'checkbox' || el.type === 'radio';
      const value = el.value === undefined ? '' : String(el.value);
      const rawText = isSelect
        ? [...el.selectedOptions].map(o => o.text).join(', ')
        : (el.innerText || value || '');
      const text = rawText.trim().replace(/\s+/g, ' ').slice(0, 60);
      const entry = { tag };
      const role = el.getAttribute('role'); if (role) entry.role = role;
      if (el.type) entry.type = el.type;
      if (el.name) entry.name = el.name;
      if (el.id) entry.id = el.id;
      const sel = selectorFor(el);
      if (sel) entry.selector = sel;
      const href = tag === 'a' ? el.getAttribute('href') : null;
      if (href && href !== '#' && !href.startsWith('javascript:')) entry.href = href;
      if (el.placeholder) entry.placeholder = el.placeholder;
      const label = el.getAttribute('aria-label'); if (label) entry.label = label;
      if (text) entry.text = text;
      if (isBox) entry.checked = el.checked;
      if (isSelect) entry.value = el.value;
      entry.at = [Math.round(r.left + r.width / 2), Math.round(r.top + r.height / 2)];
      out.push(entry);
    } catch (err) { unmeasurable++; }
  }
  const answer = { title: document.title, url: location.href, elements: out };
  if (unmeasurable) answer.unmeasurable = unmeasurable;
  return answer;
}"""
)


@dataclass(frozen=True)
class SnapshotElement:
    tag: str
    at: tuple[int, int]
    selector: str | None = None
    role: str | None = None
    element_type: str | None = None
    name: str | None = None
    element_id: str | None = None
    href: str | None = None
    placeholder: str | None = None
    label: str | None = None
    text: str | None = None
    checked: bool | None = None
    value: str | None = None
    frame: tuple[str, ...] | None = None


@dataclass(frozen=True)
class SnapshotFrame:
    frame: tuple[str, ...] | None
    url: str
    unreadable: bool = False


@dataclass(frozen=True)
class SnapshotPayload:
    title: str
    url: str
    elements: tuple[SnapshotElement, ...]
    unmeasurable: int


@dataclass(frozen=True)
class FrameSnapshotInput:
    url: str
    chain: tuple[str, ...] | None
    payload: SnapshotPayload | None
    offset: tuple[int, int]


def _expect_string(raw: dict[str, object], key: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str):
        raise ServerError(
            ErrorCode.BROWSER_FAILURE,
            f"snapshot payload field {key!r} must be a string",
        )
    return value


def _optional_string(raw: dict[str, object], key: str) -> str | None:
    value = raw.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ServerError(
            ErrorCode.BROWSER_FAILURE,
            f"snapshot payload field {key!r} must be a string",
        )
    return value


def _parse_element(raw: object) -> SnapshotElement:
    if not isinstance(raw, dict):
        raise ServerError(ErrorCode.BROWSER_FAILURE, "snapshot element must be an object")
    data: dict[str, object] = {key: value for key, value in raw.items() if isinstance(key, str)}
    coordinates = data.get("at")
    if (
        not isinstance(coordinates, list)
        or len(coordinates) != 2
        or not all(
            isinstance(coordinate, (int, float))
            and not isinstance(coordinate, bool)
            and math.isfinite(float(coordinate))
            for coordinate in coordinates
        )
    ):
        raise ServerError(ErrorCode.BROWSER_FAILURE, "snapshot element 'at' must be [x, y]")
    at_x = int(coordinates[0])
    at_y = int(coordinates[1])
    checked = data.get("checked")
    if checked is not None and not isinstance(checked, bool):
        raise ServerError(ErrorCode.BROWSER_FAILURE, "snapshot element 'checked' must be a boolean")
    return SnapshotElement(
        tag=_expect_string(data, "tag"),
        at=(at_x, at_y),
        selector=_optional_string(data, "selector"),
        role=_optional_string(data, "role"),
        element_type=_optional_string(data, "type"),
        name=_optional_string(data, "name"),
        element_id=_optional_string(data, "id"),
        href=_optional_string(data, "href"),
        placeholder=_optional_string(data, "placeholder"),
        label=_optional_string(data, "label"),
        text=_optional_string(data, "text"),
        checked=checked,
        value=_optional_string(data, "value"),
    )


def parse_snapshot_payload(raw: object) -> SnapshotPayload:
    if not isinstance(raw, dict):
        raise ServerError(ErrorCode.BROWSER_FAILURE, "snapshot payload must be an object")
    data: dict[str, object] = {key: value for key, value in raw.items() if isinstance(key, str)}
    raw_elements = data.get("elements")
    if not isinstance(raw_elements, list):
        raise ServerError(ErrorCode.BROWSER_FAILURE, "snapshot payload 'elements' must be a list")
    unmeasurable_raw = data.get("unmeasurable", 0)
    if not isinstance(unmeasurable_raw, int) or isinstance(unmeasurable_raw, bool):
        raise ServerError(
            ErrorCode.BROWSER_FAILURE,
            "snapshot payload 'unmeasurable' must be an integer",
        )
    return SnapshotPayload(
        title=_expect_string(data, "title"),
        url=_expect_string(data, "url"),
        elements=tuple(_parse_element(element) for element in raw_elements),
        unmeasurable=unmeasurable_raw,
    )


def offset_element(element: SnapshotElement, offset_x: int, offset_y: int) -> SnapshotElement:
    if offset_x == 0 and offset_y == 0:
        return element
    return replace(element, at=(element.at[0] + offset_x, element.at[1] + offset_y))


def attach_frame(element: SnapshotElement, frame: tuple[str, ...]) -> SnapshotElement:
    return replace(element, frame=frame)


def element_to_json(element: SnapshotElement) -> dict[str, object]:
    payload: dict[str, object] = {"tag": element.tag, "at": [element.at[0], element.at[1]]}
    if element.selector is not None:
        payload["selector"] = element.selector
    if element.role is not None:
        payload["role"] = element.role
    if element.element_type is not None:
        payload["type"] = element.element_type
    if element.name is not None:
        payload["name"] = element.name
    if element.element_id is not None:
        payload["id"] = element.element_id
    if element.href is not None:
        payload["href"] = element.href
    if element.placeholder is not None:
        payload["placeholder"] = element.placeholder
    if element.label is not None:
        payload["label"] = element.label
    if element.text is not None:
        payload["text"] = element.text
    if element.checked is not None:
        payload["checked"] = element.checked
    if element.value is not None:
        payload["value"] = element.value
    if element.frame is not None:
        payload["frame"] = list(element.frame)
    return payload


def frame_to_json(frame: SnapshotFrame) -> dict[str, object]:
    payload: dict[str, object] = {"url": frame.url}
    if frame.frame is not None:
        payload["frame"] = list(frame.frame)
    if frame.unreadable:
        payload["unreadable"] = True
    return payload


def parse_position(value: object) -> tuple[int, int]:
    if (
        not isinstance(value, list)
        or len(value) != 2
        or not all(
            isinstance(coordinate, (int, float))
            and not isinstance(coordinate, bool)
            and math.isfinite(float(coordinate))
            for coordinate in value
        )
    ):
        raise ServerError(
            ErrorCode.BROWSER_FAILURE,
            "could not read the frame position",
        )
    return (int(value[0]), int(value[1]))


def format_snapshot(
    *,
    title: str,
    url: str,
    elements: Sequence[SnapshotElement],
    frames: Sequence[SnapshotFrame] = (),
    unmeasurable: int = 0,
) -> str:
    payload: dict[str, object] = {
        "title": title,
        "url": url,
        "interactive_elements": [element_to_json(element) for element in elements],
    }
    if frames:
        payload["frames"] = [frame_to_json(frame) for frame in frames]
    if unmeasurable:
        payload["unmeasurable"] = unmeasurable
    return json.dumps(payload, ensure_ascii=False)


def merge_snapshot_payloads(
    main_payload: SnapshotPayload,
    frame_snapshots: Sequence[FrameSnapshotInput],
) -> str:
    elements = list(main_payload.elements)
    frames: list[SnapshotFrame] = []
    total_unmeasurable = main_payload.unmeasurable
    for frame_snapshot in frame_snapshots:
        if frame_snapshot.payload is None or frame_snapshot.chain is None:
            frames.append(
                SnapshotFrame(
                    frame=frame_snapshot.chain,
                    url=frame_snapshot.url,
                    unreadable=True,
                )
            )
            continue
        frames.append(SnapshotFrame(frame=frame_snapshot.chain, url=frame_snapshot.url))
        total_unmeasurable += frame_snapshot.payload.unmeasurable
        elements.extend(
            attach_frame(
                offset_element(
                    element,
                    frame_snapshot.offset[0],
                    frame_snapshot.offset[1],
                ),
                frame_snapshot.chain,
            )
            for element in frame_snapshot.payload.elements
        )
    return format_snapshot(
        title=main_payload.title,
        url=main_payload.url,
        elements=elements,
        frames=frames,
        unmeasurable=total_unmeasurable,
    )
