"""Shared HTML-to-text conversion for job intake."""
from bs4 import BeautifulSoup

from src.parsing.text_utilities import normalize_text

_BLOCK_TAGS = ["p", "div", "br", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol",
               "tr", "section", "article", "table", "blockquote"]


def soup_to_text(soup) -> str:
    """Convert a parsed (and already pruned) tree to normalized text. Mutates the tree."""
    for tag in soup.find_all(["script", "style"]):
        tag.decompose()
    for li in soup.find_all("li"):
        li.insert_before("\n- ")
        li.insert_after("\n")
    for tag in soup.find_all(_BLOCK_TAGS):
        tag.insert_before("\n")
        tag.insert_after("\n")
    return normalize_text(soup.get_text())


def html_to_text(html: str) -> str:
    """HTML fragment -> text with `- ` bullets, headings/paragraphs on their own lines."""
    if not html:
        return ""
    return soup_to_text(BeautifulSoup(html, "html.parser"))
