"""A clipboard button. The browser copies the text; nothing is sent anywhere."""
import html

_PAGE = """<style>
body{margin:0;font:14px "Source Sans Pro",Arial,sans-serif}
button{font:inherit;min-height:40px;padding:6px 14px;border:1px solid #cbd3dc;border-radius:8px;background:#fff;color:#31333f;cursor:pointer}
button:focus-visible{outline:2px solid #4a7ba6;outline-offset:-2px}
textarea{position:absolute;left:-9999px}
</style>
<button type="button" aria-live="polite">Roon 검색어 복사</button>
<textarea readonly tabindex="-1" aria-hidden="true">TEXT</textarea>
<script>
const button = document.querySelector('button'), field = document.querySelector('textarea');
const label = button.textContent;
function fallback() {
  field.focus({preventScroll: true});
  field.setSelectionRange(0, field.value.length);
  try { return document.execCommand('copy'); } catch (error) { return false; }
}
button.addEventListener('click', async () => {
  let copied = false;
  try { await navigator.clipboard.writeText(field.value); copied = true; } catch (error) { copied = fallback(); }
  button.textContent = copied ? '복사했습니다' : '복사하지 못했습니다. 아래 글자를 직접 선택해 주세요';
  button.focus({preventScroll: true});
  setTimeout(() => { button.textContent = label; }, 2500);
});
</script>"""


def copy_page(text):
    return _PAGE.replace('TEXT', html.escape(text))
