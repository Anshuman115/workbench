async function notesMarkdownContract() {
  const assert = (pass, message) => { if (!pass) throw new Error(message); };
  const until = async (predicate) => { for (let i = 0; i < 140; i++) { if (predicate()) return; await new Promise(resolve => setTimeout(resolve, 30)); } throw new Error('Timed out waiting for the UI'); };
  const results = [];
  const done = name => results.push({ name, pass: true });
  const close = () => document.querySelectorAll('dialog[open]').forEach(node => node.close());
  const run = String(Date.now());
  close();
  await showView('notes');
  assert(document.querySelector('[data-action="import-notes"]'), 'Notes must offer Markdown import');
  done('Notes view offers Markdown import');

  document.querySelector('[data-action="new-entry"]').click();
  await until(() => document.querySelector('#entry-dialog').open);
  assert(document.querySelector('[data-md-mode="preview"]'), 'The note editor must offer a Preview switch');
  assert(document.querySelector('#entry-download').hidden, 'A new note must not offer a download');
  done('A new note offers Write and Preview but no download');

  const body = '# Heading ' + run + '\n\nSome **bold** and *italic* text.\n\n- one\n- two\n\n```js\nconst x = 1;\n```\n\n> quoted\n\n| a | b |\n|---|---|\n| 1 | 2 |\n';
  document.querySelector('#entry-content').value = body;
  document.querySelector('[data-md-mode="preview"]').click();
  await until(() => { const pane = document.querySelector('#entry-preview'); return pane && !pane.hidden && pane.querySelector('h1'); });
  const pane = document.querySelector('#entry-preview');
  assert(pane.querySelector('h1').textContent === 'Heading ' + run, 'Preview did not render the heading');
  assert(pane.querySelector('strong') && pane.querySelector('em'), 'Preview did not render emphasis');
  assert(pane.querySelectorAll('li').length === 2, 'Preview did not render the list');
  assert(pane.querySelector('pre code') && pane.querySelector('pre code').textContent.includes('const x = 1;'), 'Preview did not render the code block');
  assert(pane.querySelector('blockquote') && pane.querySelector('th'), 'Preview did not render the quote or table');
  assert(pane.offsetParent !== null, 'The preview must be visible');
  assert(document.querySelector('#entry-content').offsetParent === null, 'The editor must be hidden while previewing');
  done('Preview renders headings, emphasis, lists, code, quotes and tables');

  document.querySelector('[data-md-mode="write"]').click();
  await until(() => document.querySelector('#entry-content').offsetParent !== null);
  assert(document.querySelector('#entry-content').value === body, 'Switching back to Write changed the text');
  done('Switching back to Write keeps the exact Markdown source');

  document.querySelector('#entry-form').requestSubmit();
  await until(() => !document.querySelector('#entry-dialog').open);
  const found = await api('/api/entries?kind=note&q=' + encodeURIComponent(run));
  assert(found.total === 1, 'The Markdown note was not saved');
  const note = await api('/api/entries/' + found.entries[0].id);
  assert(note.content === body, 'The saved note lost its Markdown source');
  assert(note.title === 'Heading ' + run, 'The note title must come from the heading line');
  done('A Markdown note saves with its source unchanged');

  await until(() => Boolean(document.querySelector('[data-edit="' + note.id + '"]')));
  document.querySelector('[data-edit="' + note.id + '"]').click();
  await until(() => document.querySelector('#entry-dialog').open);
  const download = document.querySelector('#entry-download');
  assert(download && !download.hidden, 'A saved note must offer a Markdown download');
  const exported = await (await fetch('/api/entries/' + note.id + '/markdown')).text();
  assert(exported.includes('title: ') && exported.includes('# Heading ' + run), 'The Markdown download is missing its title or heading');
  done('A saved note exposes its Markdown file');
  document.querySelector('[data-md-mode="preview"]').click();
  await until(() => { const node = document.querySelector('#entry-preview'); return node && !node.hidden && node.querySelector('h1'); });
  done('A saved note reopens in Preview');
  if (window.innerWidth <= 820) {
    // offsetHeight ignores the press-time transform, so the assertion measures the touch target itself.
    const heights = [...document.querySelectorAll('.md-switch button')].map(node => node.offsetHeight);
    assert(heights.length === 2 && heights.every(height => height >= 44), 'Preview controls must reach 44px on mobile');
    done('Preview controls stay tappable on mobile');
  }
  close();

  document.querySelector('[data-action="new-entry"]').click();
  await until(() => document.querySelector('#entry-dialog').open);
  document.querySelector('#entry-content').value = '<img src=x onerror="window.__xss = 1">\n\n<script>window.__xss = 2</script>\n\n[link](javascript:alert(1))';
  document.querySelector('[data-md-mode="preview"]').click();
  await until(() => { const node = document.querySelector('#entry-preview'); return node && !node.hidden && node.innerHTML.trim().length > 0; });
  assert(!document.querySelector('#entry-preview img'), 'Preview must not render raw images');
  assert(!document.querySelector('#entry-preview script'), 'Preview must not keep script tags');
  assert(!document.querySelector('#entry-preview [onerror]'), 'Preview must not keep event handler attributes');
  assert(!document.querySelector('#entry-preview a[href^="javascript"]'), 'Preview must not keep javascript links');
  assert(typeof window.__xss === 'undefined', 'Preview executed stored script');
  done('Preview neutralises script, image and javascript-link markup');
  close();
  return results;
}
