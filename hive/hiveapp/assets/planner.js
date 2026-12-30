// The server validates selections and constructs the final read-only review.
const choices = [...document.querySelectorAll('#plan-form input[data-group]')];
const count = document.getElementById('plan-count');
function refresh() {
  const selected = choices.filter((item) => item.checked).length;
  if (count) count.textContent = selected + ' of ' + choices.length + ' selected';
  for (const item of choices) {
    const card = item.closest('.plan-task');
    const historyChoice = card.querySelector('[data-history]');
    if (historyChoice) historyChoice.required = item.checked;
    card.classList.toggle('deferred', !item.checked);
    for (const field of card.querySelectorAll('input:not([type=checkbox]),textarea')) {
      field.required = item.checked && !(field.tagName === 'TEXTAREA' && historyChoice?.value?.startsWith('reuse:'));
    }
  }
}
if (choices.length) {
  for (const select of document.querySelectorAll('[data-history]')) select.addEventListener('change', refresh);
  for (const item of choices) {
    item.addEventListener('change', () => {
      if (item.dataset.group !== '0') {
        for (const other of choices) {
          if (other.dataset.group === item.dataset.group) other.checked = item.checked;
        }
      }
      refresh();
    });
  }
  refresh();
  window.addEventListener('pageshow', refresh);
}
const example = document.getElementById('plan-example');
const brief = document.getElementById('brief');
if (example && brief) {
  const toggle = () => { example.hidden = Boolean(brief.value.trim()); };
  brief.addEventListener('input', toggle);
  toggle();
}
