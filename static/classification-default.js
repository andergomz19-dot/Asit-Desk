const kindField = document.querySelector('select[name="kind"]');
kindField?.addEventListener('change', () => {
  const defaults = [...kindField.form.querySelectorAll('[data-kind-default]')];
  const selected = defaults.find(item => item.dataset.kindDefault === kindField.value);
  if (selected) kindField.form.elements.priority.value = selected.dataset.priority;
});

// El administrador puede cambiar el área, pero el responsable siempre se limita a ella.
const detailAssignment=document.querySelector('#detail-assignment-data');
if(detailAssignment){
  const {people,selected}=JSON.parse(detailAssignment.textContent);
  const form=detailAssignment.closest('form'),area=form.elements.area,responsible=form.elements.assignee;
  function refreshResponsible(previous){
    const eligible=people[area.value]||[];
    responsible.replaceChildren(new Option('Sin asignar',''),...eligible.map(u=>new Option(u.name,u.id)));
    if(eligible.some(u=>String(u.id)===String(previous)))responsible.value=String(previous);
  }
  refreshResponsible(selected);
  area.addEventListener('change',()=>refreshResponsible(responsible.value));
}
