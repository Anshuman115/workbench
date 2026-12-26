async function captureResponsiveContract() {
  const results = [];
  const check = (name, pass, detail) => results.push({name,pass:Boolean(pass),detail});
  const visible = node => node.getClientRects().length && getComputedStyle(node).visibility !== 'hidden';
  document.querySelectorAll('dialog[open]').forEach(node => node.close());
  await showView('notes');
  if (innerWidth <= 820) {
    document.querySelector('#menu-toggle').click();
    await new Promise(resolve => setTimeout(resolve, 220));
    const button = document.querySelector('[data-view="notes"]');
    const rect = button.getBoundingClientRect();
    const hit = document.elementFromPoint(rect.left + rect.width / 2,rect.top + rect.height / 2);
    check('Mobile navigation is above its backdrop', hit?.closest('[data-view]') === button, hit?.outerHTML.slice(0,120));
    document.querySelector('#menu-toggle').click();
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
