/* Icons from Lucide, https://lucide.dev

ISC License

Copyright (c) 2026 Lucide Icons and Contributors

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.

---

The following Lucide icons are derived from the Feather project:

airplay, alert-circle, alert-octagon, alert-triangle, aperture, arrow-down-circle, arrow-down-left, arrow-down-right, arrow-down, arrow-left-circle, arrow-left, arrow-right-circle, arrow-right, arrow-up-circle, arrow-up-left, arrow-up-right, arrow-up, at-sign, calendar, cast, check, chevron-down, chevron-left, chevron-right, chevron-up, chevrons-down, chevrons-left, chevrons-right, chevrons-up, circle, clipboard, clock, code, columns, command, compass, corner-down-left, corner-down-right, corner-left-down, corner-left-up, corner-right-down, corner-right-up, corner-up-left, corner-up-right, crosshair, database, divide-circle, divide-square, dollar-sign, download, external-link, feather, frown, hash, headphones, help-circle, info, italic, key, layout, life-buoy, link-2, link, loader, lock, log-in, log-out, maximize, meh, minimize, minimize-2, minus-circle, minus-square, minus, monitor, moon, more-horizontal, more-vertical, move, music, navigation-2, navigation, octagon, pause-circle, percent, plus-circle, plus-square, plus, power, radio, rss, search, server, share, shopping-bag, sidebar, smartphone, smile, square, table-2, tablet, target, terminal, trash-2, trash, triangle, tv, type, upload, x-circle, x-octagon, x-square, x, zoom-in, zoom-out

The MIT License (MIT) (for the icons listed above)

Copyright (c) 2013-present Cole Bemis

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
*/
const ICONS = {
  "layout-dashboard": "<rect width='7' height='9' x='3' y='3' rx='1' /><rect width='7' height='5' x='14' y='3' rx='1' /><rect width='7' height='9' x='14' y='12' rx='1' /><rect width='7' height='5' x='3' y='16' rx='1' />",
  "calendar-days": "<path d='M8 2v3' /><path d='M16 2v3' /><rect x='3' y='3' width='18' height='18' rx='2' /><path d='M3 9h18' /><path d='M8 13h.01' /><path d='M12 13h.01' /><path d='M16 13h.01' /><path d='M8 17h.01' /><path d='M12 17h.01' /><path d='M16 17h.01' />",
  "phone": "<path d='M13.832 16.568a1 1 0 0 0 1.213-.303l.355-.465A2 2 0 0 1 17 15h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2A18 18 0 0 1 2 4a2 2 0 0 1 2-2h3a2 2 0 0 1 2 2v3a2 2 0 0 1-.8 1.6l-.468.351a1 1 0 0 0-.292 1.233 14 14 0 0 0 6.392 6.384' />",
  "phone-call": "<path d='M13 2a9 9 0 0 1 9 9' /><path d='M13 6a5 5 0 0 1 5 5' /><path d='M13.832 16.568a1 1 0 0 0 1.213-.303l.355-.465A2 2 0 0 1 17 15h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2A18 18 0 0 1 2 4a2 2 0 0 1 2-2h3a2 2 0 0 1 2 2v3a2 2 0 0 1-.8 1.6l-.468.351a1 1 0 0 0-.292 1.233 14 14 0 0 0 6.392 6.384' />",
  "phone-incoming": "<path d='M16 2v6h6' /><path d='m22 2-6 6' /><path d='M13.832 16.568a1 1 0 0 0 1.213-.303l.355-.465A2 2 0 0 1 17 15h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2A18 18 0 0 1 2 4a2 2 0 0 1 2-2h3a2 2 0 0 1 2 2v3a2 2 0 0 1-.8 1.6l-.468.351a1 1 0 0 0-.292 1.233 14 14 0 0 0 6.392 6.384' />",
  "phone-outgoing": "<path d='m16 8 6-6' /><path d='M22 8V2h-6' /><path d='M13.832 16.568a1 1 0 0 0 1.213-.303l.355-.465A2 2 0 0 1 17 15h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2A18 18 0 0 1 2 4a2 2 0 0 1 2-2h3a2 2 0 0 1 2 2v3a2 2 0 0 1-.8 1.6l-.468.351a1 1 0 0 0-.292 1.233 14 14 0 0 0 6.392 6.384' />",
  "phone-forwarded": "<path d='M14 6h8' /><path d='m18 2 4 4-4 4' /><path d='M13.832 16.568a1 1 0 0 0 1.213-.303l.355-.465A2 2 0 0 1 17 15h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2A18 18 0 0 1 2 4a2 2 0 0 1 2-2h3a2 2 0 0 1 2 2v3a2 2 0 0 1-.8 1.6l-.468.351a1 1 0 0 0-.292 1.233 14 14 0 0 0 6.392 6.384' />",
  "phone-missed": "<path d='m16 2 6 6' /><path d='m22 2-6 6' /><path d='M13.832 16.568a1 1 0 0 0 1.213-.303l.355-.465A2 2 0 0 1 17 15h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2A18 18 0 0 1 2 4a2 2 0 0 1 2-2h3a2 2 0 0 1 2 2v3a2 2 0 0 1-.8 1.6l-.468.351a1 1 0 0 0-.292 1.233 14 14 0 0 0 6.392 6.384' />",
  "route": "<path d='M9 5h8.5a1 1 0 0 1 0 7h-11a1 1 0 0 0 0 7H15' /><circle cx='18' cy='19' r='3' /><circle cx='6' cy='5' r='3' />",
  "megaphone": "<path d='M11 6a13 13 0 0 0 8.4-2.8A1 1 0 0 1 21 4v12a1 1 0 0 1-1.6.8A13 13 0 0 0 11 14H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z' /><path d='M6 14a12 12 0 0 0 2.4 7.2 2 2 0 0 0 3.2-2.4A8 8 0 0 1 10 14' /><path d='M8 6v8' />",
  "sliders-horizontal": "<path d='M10 5H3' /><path d='M12 19H3' /><path d='M14 3v4' /><path d='M16 17v4' /><path d='M21 12h-9' /><path d='M21 19h-5' /><path d='M21 5h-7' /><path d='M8 10v4' /><path d='M8 12H3' />",
  "search": "<path d='m21 21-4.34-4.34' /><circle cx='11' cy='11' r='8' />",
  "play": "<path d='M5 5a2 2 0 0 1 3.008-1.728l11.997 6.998a2 2 0 0 1 .003 3.458l-12 7A2 2 0 0 1 5 19z' />",
  "pause": "<rect x='14' y='3' width='5' height='18' rx='1' /><rect x='5' y='3' width='5' height='18' rx='1' />",
  "volume-2": "<path d='M11 4.702a.705.705 0 0 0-1.203-.498L6.413 7.587A1.4 1.4 0 0 1 5.416 8H3a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2.416a1.4 1.4 0 0 1 .997.413l3.383 3.384A.705.705 0 0 0 11 19.298z' /><path d='M16 9a5 5 0 0 1 0 6' /><path d='M19.364 18.364a9 9 0 0 0 0-12.728' />",
  "skip-forward": "<path d='M21 4v16' /><path d='M6.029 4.285A2 2 0 0 0 3 6v12a2 2 0 0 0 3.029 1.715l9.997-5.998a2 2 0 0 0 .003-3.432z' />",
  "skip-back": "<path d='M17.971 4.285A2 2 0 0 1 21 6v12a2 2 0 0 1-3.029 1.715l-9.997-5.998a2 2 0 0 1-.003-3.432z' /><path d='M3 20V4' />",
  "chevron-left": "<path d='m15 18-6-6 6-6' />",
  "chevron-right": "<path d='m9 18 6-6-6-6' />",
  "arrow-right": "<path d='M5 12h14' /><path d='m12 5 7 7-7 7' />",
  "arrow-up": "<path d='m5 12 7-7 7 7' /><path d='M12 19V5' />",
  "x": "<path d='M18 6 6 18' /><path d='m6 6 12 12' />",
  "plus": "<path d='M5 12h14' /><path d='M12 5v14' />",
  "check": "<path d='M20 6 9 17l-5-5' />",
  "clock": "<circle cx='12' cy='12' r='10' /><path d='M12 6v6l4 2' />",
  "user": "<path d='M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2' /><circle cx='12' cy='7' r='4' />",
  "users": "<path d='M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2' /><path d='M16 3.128a4 4 0 0 1 0 7.744' /><path d='M22 21v-2a4 4 0 0 0-3-3.87' /><circle cx='9' cy='7' r='4' />",
  "headset": "<path d='M3 11h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zm0 0a9 9 0 1 1 18 0m0 0v5a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2z' /><path d='M21 16v2a4 4 0 0 1-4 4h-5' />",
  "siren": "<path d='M7 18v-6a5 5 0 1 1 10 0v6' /><path d='M5 21a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-1a2 2 0 0 0-2-2H7a2 2 0 0 0-2 2z' /><path d='M21 12h1' /><path d='M18.5 4.5 18 5' /><path d='M2 12h1' /><path d='M12 2v1' /><path d='m4.929 4.929.707.707' /><path d='M12 12v6' />",
  "languages": "<path d='m5 8 6 6' /><path d='m4 14 6-6 2-3' /><path d='M2 5h12' /><path d='M7 2h1' /><path d='m22 22-5-10-5 10' /><path d='M14 18h6' />",
  "mic-off": "<path d='M12 19v3' /><path d='M15 9.34V5a3 3 0 0 0-5.68-1.33' /><path d='M16.95 16.95A7 7 0 0 1 5 12v-2' /><path d='M18.89 13.23A7 7 0 0 0 19 12v-2' /><path d='m2 2 20 20' /><path d='M9 9v3a3 3 0 0 0 5.12 2.12' />",
  "mic": "<path d='M12 19v3' /><path d='M19 10v2a7 7 0 0 1-14 0v-2' /><rect x='9' y='2' width='6' height='13' rx='3' />",
  "shield-check": "<path d='M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z' /><path d='m9 12 2 2 4-4' />",
  "shield-alert": "<path d='M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z' /><path d='M12 8v4' /><path d='M12 16h.01' />",
  "bot": "<path d='M12 8V4H8' /><rect width='16' height='12' x='4' y='8' rx='2' /><path d='M2 14h2' /><path d='M20 14h2' /><path d='M15 13v2' /><path d='M9 13v2' />",
  "message-square": "<path d='M22 17a2 2 0 0 1-2 2H6.828a2 2 0 0 0-1.414.586l-2.202 2.202A.71.71 0 0 1 2 21.286V5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2z' />",
  "send": "<path d='M10.03 15.76a3 3 0 0 0-1.8-1.8l-5.71-2.08a1 1 0 0 1 .1-1.8l17-7a1 1 0 0 1 1.3 1.3l-7 17a1 1 0 0 1-1.86-.04z' /><path d='M20.7 3.3 9.34 14.66' />",
  "list-checks": "<path d='M13 5h8' /><path d='M13 12h8' /><path d='M13 19h8' /><path d='m3 17 2 2 4-4' /><path d='m3 7 2 2 4-4' />",
  "hourglass": "<path d='M5 22h14' /><path d='M5 2h14' /><path d='M17 22v-4.172a2 2 0 0 0-.586-1.414L12 12l-4.414 4.414A2 2 0 0 0 7 17.828V22' /><path d='M7 2v4.172a2 2 0 0 0 .586 1.414L12 12l4.414-4.414A2 2 0 0 0 17 6.172V2' />",
  "undo-2": "<path d='M9 14 4 9l5-5' /><path d='M4 9h10.5a5.5 5.5 0 0 1 5.5 5.5 5.5 5.5 0 0 1-5.5 5.5H11' />",
  "trash-2": "<path d='M10 11v6' /><path d='M14 11v6' /><path d='M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6' /><path d='M3 6h18' /><path d='M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2' />",
  "rotate-ccw": "<path d='M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8' /><path d='M3 3v5h5' />",
  "gauge": "<path d='m12 14 4-4' /><path d='M3.34 19a10 10 0 1 1 17.32 0' />",
  "trending-up": "<path d='M16 7h6v6' /><path d='m22 7-8.5 8.5-5-5L2 17' />",
  "flask-conical": "<path d='M14 2v6a2 2 0 0 0 .245.96l5.51 10.08A2 2 0 0 1 18 22H6a2 2 0 0 1-1.755-2.96l5.51-10.08A2 2 0 0 0 10 8V2' /><path d='M6.453 15h11.094' /><path d='M8.5 2h7' />",
  "book-open": "<path d='M12 5v16' /><path d='M20.001 19A2 2 0 0 0 22 17V5a2 2 0 0 0-1.999-2L16 3.002A5 5 0 0 0 12 5a5 5 0 0 0-4-2H4a2 2 0 0 0-2 2v12a2 2 0 0 0 1.999 2H8a5 5 0 0 1 4 2 5 5 0 0 1 4-2z' />",
  "scale": "<path d='M12 3v18' /><path d='m19 8 3 8a5 5 0 0 1-6 0zV7' /><path d='M3 7h1a17 17 0 0 0 8-2 17 17 0 0 0 8 2h1' /><path d='m5 8 3 8a5 5 0 0 1-6 0zV7' /><path d='M7 21h10' />",
  "settings": "<path d='M9.671 4.136a2.34 2.34 0 0 1 4.659 0 2.34 2.34 0 0 0 3.319 1.915 2.34 2.34 0 0 1 2.33 4.033 2.34 2.34 0 0 0 0 3.831 2.34 2.34 0 0 1-2.33 4.033 2.34 2.34 0 0 0-3.319 1.915 2.34 2.34 0 0 1-4.659 0 2.34 2.34 0 0 0-3.32-1.915 2.34 2.34 0 0 1-2.33-4.033 2.34 2.34 0 0 0 0-3.831A2.34 2.34 0 0 1 6.35 6.051a2.34 2.34 0 0 0 3.319-1.915' /><circle cx='12' cy='12' r='3' />",
  "plug": "<path d='M12 22v-5' /><path d='M15 8V2' /><path d='M17 8a1 1 0 0 1 1 1v4a4 4 0 0 1-4 4h-4a4 4 0 0 1-4-4V9a1 1 0 0 1 1-1z' /><path d='M9 8V2' />",
  "webhook": "<path d='M18 16.98h-5.99c-1.1 0-1.95.94-2.48 1.9A4 4 0 0 1 2 17c.01-.7.2-1.4.57-2' /><path d='m6 17 3.13-5.78c.53-.97.1-2.18-.5-3.1a4 4 0 1 1 6.89-4.06' /><path d='m12 6 3.13 5.73C15.66 12.7 16.9 13 18 13a4 4 0 0 1 0 8' />",
  "briefcase": "<path d='M16 20V4a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16' /><rect width='20' height='14' x='2' y='6' rx='2' />",
  "scroll-text": "<path d='M15 12h-5' /><path d='M15 8h-5' /><path d='M19 17V5a2 2 0 0 0-2-2H4' /><path d='M8 21h12a2 2 0 0 0 2-2v-1a1 1 0 0 0-1-1H11a1 1 0 0 0-1 1v1a2 2 0 1 1-4 0V5a2 2 0 1 0-4 0v2a1 1 0 0 0 1 1h3' />",
  "key-round": "<path d='M2.586 17.414A2 2 0 0 0 2 18.828V21a1 1 0 0 0 1 1h3a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h1a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h.172a2 2 0 0 0 1.414-.586l.814-.814a6.5 6.5 0 1 0-4-4z' /><circle cx='16.5' cy='7.5' r='.5' fill='currentColor' />",
  "voicemail": "<circle cx='6' cy='12' r='4' /><circle cx='18' cy='12' r='4' /><line x1='6' x2='18' y1='16' y2='16' />",
  "frown": "<path d='M15 10V9' /><path d='M9 10V9' /><path d='M9 16a5 5 0 0 1 6 0' /><circle cx='12' cy='12' r='10' />",
  "calendar-x": "<path d='M8 2v3' /><path d='M16 2v3' /><rect x='3' y='3' width='18' height='18' rx='2' /><path d='M3 9h18' /><path d='m14 13-4 4' /><path d='m10 13 4 4' />",
  "calendar-check": "<path d='M8 2v3' /><path d='M16 2v3' /><rect x='3' y='3' width='18' height='18' rx='2' /><path d='M3 9h18' /><path d='m9 15 2 2 4-4' />",
  "calendar-clock": "<path d='M16 2v3' /><path d='M17 15.5v1.7l1 .625' /><path d='M21 8.936V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h3.935' /><path d='M3 9h9.873' /><path d='M8 2v3' /><circle cx='17' cy='17' r='5' />",
  "history": "<path d='M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8' /><path d='M3 3v5h5' /><path d='M12 7v5l4 2' />",
  "ear": "<path d='M6 8.5a6.5 6.5 0 1 1 13 0c0 6-6 6-6 10a3.5 3.5 0 1 1-7 0' /><path d='M15 8.5a2.5 2.5 0 0 0-5 0v1a2 2 0 1 1 0 4' />",
  "tag": "<path d='M12.586 2.586A2 2 0 0 0 11.172 2H4a2 2 0 0 0-2 2v7.172a2 2 0 0 0 .586 1.414l8.704 8.704a2.426 2.426 0 0 0 3.42 0l6.58-6.58a2.426 2.426 0 0 0 0-3.42z' /><circle cx='7.5' cy='7.5' r='.5' fill='currentColor' />",
  "activity": "<path d='M22 12h-2.48a2 2 0 0 0-1.93 1.46l-2.35 8.36a.25.25 0 0 1-.48 0L9.24 2.18a.25.25 0 0 0-.48 0l-2.35 8.36A2 2 0 0 1 4.49 12H2' />",
  "circle-help": "<circle cx='12' cy='12' r='10' /><path d='M9 9.5a3 2.5 0 0 1 6 0c0 2-2 2-3 3.5' /><path d='M12 17h.01' />",
  "keyboard": "<path d='M10 8h.01' /><path d='M12 12h.01' /><path d='M14 8h.01' /><path d='M16 12h.01' /><path d='M18 8h.01' /><path d='M6 8h.01' /><path d='M7 16h10' /><path d='M8 12h.01' /><rect width='20' height='16' x='2' y='4' rx='2' />",
  "chart-column": "<path d='M3 3v16a2 2 0 0 0 2 2h16' /><path d='M18 17V9' /><path d='M13 17V5' /><path d='M8 17v-3' />"
};
