async function captureSaveGuardContract() {
  document.querySelectorAll('dialog[open]').forEach(node => node.close());
  await showView('notes');
  document.querySelector('[data-action="new-entry"]').click();
  const text = 'Save guard QA ' + Date.now();
  document.querySelector('#entry-content').value = text;
  const realFetch = window.fetch;
  let release;
  let writes = 0;
  const gate = new Promise(resolve => { release = resolve; });
  window.fetch = async (url, options) => {
    if (url === '/api/entries' && options?.method === 'POST') { writes++; await gate; }
    return realFetch(url, options);
  };
  let guarded;
  let cancelBlocked;
  try {
    document.querySelector('#entry-form').requestSubmit();
    document.querySelector('#entry-form').requestSubmit();
    await new Promise(resolve => setTimeout(resolve, 30));
    guarded = [...document.querySelectorAll('#entry-form input,#entry-form textarea,#entry-form select,#entry-form button')].every(node => node.disabled);
    const cancel = new Event('cancel', {cancelable:true});
    document.querySelector('#entry-dialog').dispatchEvent(cancel);
    closeDialog('#entry-dialog');
    cancelBlocked = cancel.defaultPrevented && document.querySelector('#entry-dialog').open;
  } finally { release(); window.fetch = realFetch; }
  for (let i=0;i<100 && document.querySelector('#entry-dialog').open;i++) await new Promise(resolve => setTimeout(resolve,30));
  const saved = await api('/api/entries?kind=note&q=' + encodeURIComponent(text));
  return [{name:'Saving locks fields, blocks cancellation and writes exactly once',pass:guarded && cancelBlocked && writes===1 && saved.total===1, detail:{guarded,cancelBlocked,writes,total:saved.total}}];
}
