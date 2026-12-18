"""Sphinx configuration for the DslDiagramGenerator author site.

Build from the checkout root:

    sphinx-build -E -W --keep-going -b html docs/site build/docs/html

Each page directory supplies its own ``diagram.toml``; ``diagram_config`` is
deliberately left unset so the extension picks the file beside the page.
"""

from __future__ import annotations

project = "DslDiagramGenerator"
author = "DslDiagramGenerator contributors"
language = "en"

extensions = ["myst_parser", "dsl_diagram.sphinx"]

# -- MyST ------------------------------------------------------------------

source_suffix = {".md": "markdown"}
root_doc = "index"
myst_enable_extensions = ["colon_fence"]
myst_heading_anchors = 3

exclude_patterns = ["_build", "_static", "_templates", "**/.*"]
templates_path = ["_templates"]

# -- Diagrams ----------------------------------------------------------------

# Only the bundled elbow provider; configuration comes from each page
# directory's diagram.toml (no diagram_config).
diagram_providers = ["elbow"]
# The theme toggle sets data-theme="light" or "dark" on <html>; with no
# attribute, figures and site follow the operating system preference.
diagram_scheme_attribute = "data-theme"
diagram_on_error = "log"

# -- HTML ------------------------------------------------------------------

html_theme = "basic"
html_title = project
html_short_title = project
html_static_path = [
    "_static",
    # Lato Regular and Bold with their OFL licence and source note, so the
    # site's text face ships with the build (no network fonts).
    "../../dsl_diagram/starter_data/fonts",
]
html_css_files = ["site.css"]
html_js_files = ["site.js"]
html_sidebars = {"**": []}  # the layout draws its own navigation
# The visible "#" stays out of heading names; the link is named by its title.
html_permalinks_icon = '<span aria-hidden="true">#</span>'
html_show_sourcelink = False
html_copy_source = False
# Local file URLs allow the search index but block fetching result excerpts.
html_show_search_summary = False
html_show_sphinx = False
html_show_copyright = False
html_domain_indices = False
html_use_index = False

pygments_style = "bw"  # token colours come from site.css in both schemes


# -- Layout context --------------------------------------------------------


def _section_captions(app):
    """Map each page to the caption of the root toctree that reaches it."""
    builder = app.builder
    sections = getattr(builder, "_site_sections", None)
    if sections is None:
        from sphinx import addnodes

        env = app.env
        sections = {}
        root = env.get_doctree(env.config.root_doc)
        for toctree in root.findall(addnodes.toctree):
            caption = toctree.get("caption")
            if not caption:
                continue
            pending = [ref for _title, ref in toctree["entries"] if ref in env.all_docs]
            while pending:
                docname = pending.pop(0)
                if docname in sections:
                    continue
                sections[docname] = caption
                pending.extend(env.toctree_includes.get(docname, ()))
        builder._site_sections = sections
    return sections


def _page_context(app, pagename, templatename, context, doctree):
    context["site_section"] = _section_captions(app).get(pagename)


def setup(app):
    from sphinx.search.en import SearchEnglish

    class SiteEnglish(SearchEnglish):
        # "under" is a DSL keyword; English search drops it as a stop word
        # both from the index and from queries (language_data.js).
        stopwords = SearchEnglish.stopwords - {"under"}

    app.add_search_language(SiteEnglish)
    app.connect("html-page-context", _page_context)
