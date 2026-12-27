async function resourceUiContract() {
  const results = [];
  const check = (name,pass,detail) => results.push({name,pass:Boolean(pass),detail});
  document.querySelectorAll('dialog[open]').forEach(n=>n.close());
  const stamp = String(Date.now());
  const first = await api('/api/entries',{method:'POST',body:JSON.stringify({kind:'resource',url:'https://example.com/typography',title:'Typography '+stamp,content:'Review font pairing and readable interfaces.',project:'Portfolio QA '+stamp})});
  const second = await api('/api/entries',{method:'POST',body:JSON.stringify({kind:'resource',url:'https://example.com/writing',title:'human-speak skill '+stamp,content:'Improve agent-generated documentation.',project:'Writing QA '+stamp})});
  const third = await api('/api/entries',{method:'POST',body:JSON.stringify({kind:'resource',url:'https://example.com/layout',title:'Layout '+stamp,content:'Check the spacing in my app.',project:'Portfolio QA '+stamp})});
  await showView('resources');
  const group = [...document.querySelectorAll('.resource-group')].find(n=>n.querySelector('h2')?.textContent==='Portfolio QA '+stamp);
  check('Resources group matching links under a project heading',group?.querySelectorAll('[data-resource-id]').length===2);
  const row=document.querySelector('[data-resource-id="'+first.id+'"]');
  check('Saved optional descriptions appear in the resource row',row?.querySelector('.resource-description')?.textContent===first.content);
  check('The project is not repeated under each title',row && !row.textContent.includes('Portfolio QA '+stamp));
  check('Search explicitly covers titles and descriptions',document.querySelector('#search').getAttribute('aria-label').toLowerCase().includes('description'));
  state.filters.q='readble interfaces';await loadEntries();render();
  check('Fuzzy description search finds the correct resource',state.entries.some(n=>n.id===first.id) && !state.entries.some(n=>n.id===second.id));
  state.filters.q='typograpy '+stamp;await loadEntries();render();
  check('Fuzzy title search finds the correct resource',state.entries.some(n=>n.id===first.id));
  resetFilters();await refresh();
  document.activeElement?.blur();document.querySelector('#main').focus();
  document.dispatchEvent(new KeyboardEvent('keydown',{key:' ',code:'Space',bubbles:true,cancelable:true}));
  document.dispatchEvent(new KeyboardEvent('keyup',{key:' ',code:'Space',bubbles:true}));
  document.dispatchEvent(new KeyboardEvent('keydown',{key:' ',code:'Space',bubbles:true,cancelable:true}));
  check('Double-space opens a type-locked Add link popup',document.querySelector('#entry-dialog').open && document.querySelector('#entry-form').dataset.kind==='resource' && document.querySelector('#entry-dialog-title').textContent==='Add link');
  document.querySelectorAll('dialog[open]').forEach(n=>n.close());
  const keyboardCases = [
    ['input',()=>{openSearch();}],
    ['textarea',()=>{prepareEntryForm(null,'note');document.querySelector('#entry-fields textarea').focus();}],
    ['button',()=>{[...document.querySelectorAll('#add,#quick-capture')].find(n=>n.getClientRects().length).focus();}],
    ['contenteditable',()=>{const n=document.createElement('div');n.contentEditable='true';n.dataset.resourceKeyboardTest='1';document.body.append(n);n.focus();}]
  ];
  for (const [name,focus] of keyboardCases) {
    document.querySelectorAll('dialog[open]').forEach(n=>n.close());
    document.dispatchEvent(new KeyboardEvent('keydown',{key:'x',bubbles:true}));
    focus();
    const before=document.querySelectorAll('dialog[open]').length;
    for(let i=0;i<2;i++) document.dispatchEvent(new KeyboardEvent('keydown',{key:' ',code:'Space',bubbles:true,cancelable:true}));
    check('Double-space does not interrupt '+name,document.querySelectorAll('dialog[open]').length===before && !document.querySelector('#entry-dialog').open || name==='textarea' && document.querySelector('#entry-form').dataset.kind==='note');
    document.querySelector('[data-resource-keyboard-test]')?.remove();
    if(name==='input') await closeSearch();
  }
  document.querySelectorAll('dialog[open]').forEach(n=>n.close());document.querySelector('#main').focus();
  document.dispatchEvent(new KeyboardEvent('keydown',{key:'x',bubbles:true}));
  document.dispatchEvent(new KeyboardEvent('keydown',{key:' ',code:'Space',bubbles:true}));
  document.dispatchEvent(new KeyboardEvent('keydown',{key:' ',code:'Space',repeat:true,bubbles:true}));
  check('A held space does not open a dialog',!document.querySelector('#entry-dialog').open);
  document.dispatchEvent(new KeyboardEvent('keydown',{key:'x',bubbles:true}));
  for(let i=0;i<2;i++) document.dispatchEvent(new KeyboardEvent('keydown',{key:' ',code:'Space',ctrlKey:true,bubbles:true}));
  check('Modified spaces do not open a dialog',!document.querySelector('#entry-dialog').open);
  const pagingProject='Paging QA '+stamp;
  await api('/api/import',{method:'POST',body:JSON.stringify({format:'anshuman-workflows',version:1,entries:Array.from({length:251},(_,i)=>({kind:'resource',url:'https://example.com/paging/'+i,title:'Paging reference '+i,content:'A manually described browser test fixture.',project:pagingProject})),collections:[]})});
  state.filters.project=pagingProject;await loadEntries();render();
  check('More than one page exposes a load-more action',state.total===251 && Boolean(document.querySelector('[data-action="load-more"]')));
  await loadEntries(true);render();
  check('All resource links remain accessible beyond the first page',state.entries.length===251 && document.querySelectorAll('[data-resource-id]').length===251);
  resetFilters();await showView('resources');
  return results;
}
