"""Consistent MailNado chrome, using the official mail-vortex mark across UI pages.

Only HTML UI responses are modified. Email payloads, downloads, JSON and
redirects are deliberately untouched.
"""
import re

_FAVICON = '<link rel="icon" href="/static/mailnado-icon.webp" type="image/webp">'
_CSS = """<style id="mailnado-brand">
.mn-brand{display:inline-flex;align-items:center;gap:.25rem;text-decoration:none;color:#eff5ff!important;
font-family:system-ui,-apple-system,sans-serif;font-size:clamp(1.15rem,2vw,1.7rem);
font-weight:800;letter-spacing:-.055em;line-height:1.1;vertical-align:middle}
.mn-brand img{width:60px;height:50px;object-fit:contain;mix-blend-mode:screen;flex:none}
.mn-brand .mn-teal{color:#36e6c8}
.mn-brand-bar{display:block;margin:0 0 20px 0}
h1.mn-main{margin:0;line-height:1.1}
@media(max-width:540px){.mn-brand img{width:48px;height:44px}}
</style>"""
_MARK = ('<a class="mn-brand" href="/" aria-label="MailNado home">'
         '<img src="/static/mailnado-icon.webp" width="60" height="50" '
         'alt="MailNado envelope vortex logo">'
         '<span>Mail<span class="mn-teal">Nado</span></span></a>')
_WORDMARK = "<h1 class=\"mn-main\">" + _MARK + "</h1>"

def brand_page(html):
    """Enrich UI pages without changing form behavior or the email designer source."""
    if "<html" not in html.lower():
        return html
    assets = _FAVICON + _CSS
    if re.search(r"<meta\s+charset", html, re.IGNORECASE):
        html = re.sub(r"(?=<meta\s+charset)", lambda _: assets, html, count=1, flags=re.IGNORECASE)
    elif "</head>" in html:
        html = html.replace("</head>", assets + "</head>", 1)
    else:
        html = re.sub(r"(<html[^>]*>)", lambda m: m.group(1) + assets, html, count=1, flags=re.IGNORECASE)
    if "<h1>Mail<span>Nado</span></h1>" in html:
        return html.replace("<h1>Mail<span>Nado</span></h1>", _WORDMARK, 1)
    # Routes implemented in independent modules get a shared brand lockup
    # above their page title. Preserve the title's semantics and content.
    return re.sub(r"(?=<h1\b)", lambda _: '<div class="mn-brand-bar">' + _MARK + '</div>',
                  html, count=1, flags=re.IGNORECASE)

def register_branding(app):
    @app.after_request
    def mailnado_branding(response):
        if (response.status_code != 200 or
                response.mimetype != "text/html" or
                response.direct_passthrough):
            return response
        try:
            original = response.get_data(as_text=True)
            enhanced = brand_page(original)
            if enhanced != original:
                response.set_data(enhanced)
        except (UnicodeError, ValueError):
            app.logger.exception("Could not render MailNado chrome")
        return response
