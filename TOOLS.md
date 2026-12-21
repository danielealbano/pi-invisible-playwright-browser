# Tools

pi-invisible-playwright-browser exposes the 22 tools listed below, whose names all start with `browser_`, and the operations on a tab take the `tab_reservation` token returned by `browser_open_tab` or `browser_reserve_tab`, while the optional parameters are marked with `?`.

| Tool | Parameters | Purpose |
|---|---|---|
| `browser_list_tabs` | none | List open tabs with tab id, URL, title and reserved flag |
| `browser_open_tab` | `tab_url?`, `closed_shadow_root_capture?`, `tab_viewport_size?` | Open and auto-reserve a tab; optional URL, closed shadow root capture and `WxH` viewport |
| `browser_reserve_tab` | `tab_id` | Reserve an existing free tab and return a token |
| `browser_unreserve_tab` | `tab_reservation` | Release a reservation without closing the tab |
| `browser_close_tab` | `tab_reservation` | Close a reserved tab |
| `browser_resize_tab` | `tab_reservation`, `tab_viewport_size` | Resize one tab's viewport (`WxH`) |
| `browser_navigate` | `tab_reservation`, `navigation_url`, `navigation_wait_until?` | Navigate a tab; wait defaults to `domcontentloaded` |
| `browser_get_markdown` | `tab_reservation`, `element_selector?`, `frame_selector_chain?` | Read page or element content as Markdown |
| `browser_get_html` | `tab_reservation`, `element_selector?`, `frame_selector_chain?` | Read page or element `outerHTML` |
| `browser_eval_js` | `tab_reservation`, `script_expression`, `frame_selector_chain?` | Evaluate JavaScript in the page or frame |
| `browser_screenshot_selector` | `tab_reservation`, `element_selector`, `frame_selector_chain?`, `screenshot_name` | Save an element screenshot as PNG |
| `browser_screenshot_full` | `tab_reservation`, `screenshot_name` | Save a full-page screenshot as PNG |
| `browser_watch` | `tab_reservation`, `screenshot_name` | Save a viewport screenshot as PNG |
| `browser_snapshot` | `tab_reservation`, `frame_selector_chain?` | Return interactive elements with selectors, coordinates and frame paths |
| `browser_click` | `tab_reservation`, `element_selector`, `frame_selector_chain?` | Click an element |
| `browser_click_at` | `tab_reservation`, `x`, `y`, `pointer_hold_seconds?` | Click viewport coordinates |
| `browser_drag` | `tab_reservation`, `pointer_strokes` | Drag along pointer strokes |
| `browser_type` | `tab_reservation`, `element_selector`, `field_text`, `frame_selector_chain?` | Type into a field |
| `browser_select_option` | `tab_reservation`, `element_selector`, `option_value`, `frame_selector_chain?` | Choose a select option by value or label |
| `browser_press_key` | `tab_reservation`, `keyboard_key` | Press a key in the focused tab |
| `browser_upload_files` | `tab_reservation`, `element_selector`, `upload_file_paths`, `frame_selector_chain?` | Attach local files to a file input |
| `browser_shutdown_server` | none | Gracefully stop the server, browser, Xvfb, watchdog and socket; next tool call restarts |

Selectors pierce open shadow roots automatically, while closed shadow roots need `closed_shadow_root_capture=true` on `browser_open_tab`, after which each host exposes its root as `__piClosedShadowRoot` to `browser_snapshot` and `browser_eval_js`.
Frames are addressed with `frame_selector_chain`, which is the frame path that `browser_snapshot` reports next to the selectors and coordinates of the elements it returns.
The `tab_viewport_size` parameter takes a `WxH` value such as `1280x720` and changes only the viewport of that tab, leaving the browser window, the screen dimensions and the other tabs as they are.
