async function captureResponsiveContract() {
  const results = [];
  const check = (name, pass, detail) => results.push({name,pass:Boolean(pass),detail});
  const visible = node => node.getClientRects().length && getComputedStyle(node).visibility !== 'hidden';
  document.querySelectorAll('dialog[open]').forEach(node => node.close());
  await showView('notes');
  if (innerWidth <= 820) {
    const tabs = [...document.querySelectorAll('.tab-bar button')];
    check('Every tab is on screen, reachable and at least 44px tall', tabs.length === 5 && tabs.every(button => {
      const rect = button.getBoundingClientRect();
      return rect.height >= 44 && rect.bottom <= innerHeight && document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2)?.closest('button') === button;
    }));
    const reachable = new Set([...document.querySelectorAll('.tab-bar [data-view], .kind-tabs [data-view], #more-dialog [data-view]')].map(button => button.dataset.view));
    check('Every view can be reached without the sidebar', Object.keys(VIEWS).every(view => reachable.has(view)), [...reachable]);
    document.querySelector('[data-action="more"]').click();
    document.querySelector('#more-dialog [data-view="archive"]').click();
    await new Promise(resolve => setTimeout(resolve, 300));
    check('More opens a view and closes itself', state.view === 'archive' && !document.querySelector('#more-dialog').open);
    await showView('notes');
  }
  document.querySelector('[data-action="new-entry"]').click();
  const dialog = document.querySelector('#entry-dialog');
  await new Promise(resolve => setTimeout(resolve, 200));
  check('Note dialog fits the viewport width', dialog.scrollWidth <= dialog.clientWidth + 1 && dialog.getBoundingClientRect().left >= 0, {scroll:dialog.scrollWidth,client:dialog.clientWidth});
  if (innerWidth <= 820) {
    check('Mobile note text avoids input zoom', parseFloat(getComputedStyle(document.querySelector('#entry-content')).fontSize) >= 16, getComputedStyle(document.querySelector('#entry-content')).fontSize);
    const targets = [...dialog.querySelectorAll('button,summary')].filter(visible);
    check('Mobile capture controls have 44px targets', targets.every(node => node.getBoundingClientRect().height >= 44), targets.map(node => ({text:node.textContent.trim(),height:node.getBoundingClientRect().height})));
  }
  dialog.close();
  check('Page has no horizontal overflow', document.documentElement.scrollWidth <= innerWidth, document.documentElement.scrollWidth);
  return results;
}
