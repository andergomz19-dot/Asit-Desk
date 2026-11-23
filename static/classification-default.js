const kindField = document.querySelector('select[name="kind"]');
kindField?.addEventListener('change', () => {
  const defaults = [...kindField.form.querySelectorAll('[data-kind-default]')];
  const selected = defaults.find(item => item.dataset.kindDefault === kindField.value);
  if (selected) kindField.form.elements.priority.value = selected.dataset.priority;
});
