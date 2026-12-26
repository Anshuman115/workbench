async function screenshotCaptureContract() {
  const results = [];
  const check = (name, pass, detail) => results.push({ name, pass: Boolean(pass), detail });
  document.querySelectorAll('dialog[open]').forEach(n => n.close());
  state.uploadQueue = [];
  queueFiles([new File(['png bytes'], 'Screenshot 2026-10-25 at 8.15.00\u202fPM.png', { type: '' })]);
  check('Mac filename with empty browser MIME enters the queue', state.uploadQueue.length === 1);
  state.uploadQueue = [];
  queueFiles([new File(['tiff bytes'], 'Screenshot.tiff', { type: 'image/tiff' })]);
  check('TIFF enters the queue', state.uploadQueue.length === 1);
  state.uploadQueue = [];
  queueFiles([new File([new Uint8Array(9 * 1024 * 1024)], 'Screenshot.png', { type: 'image/png' })]);
  check('Screenshots above the old 8 MiB limit enter the queue', state.uploadQueue.length === 1);
  state.uploadQueue = [];
  const canvas = document.createElement('canvas'); canvas.width = 32; canvas.height = 24;
  const blob = await new Promise(resolve => canvas.toBlob(resolve));
  const transfer = new DataTransfer(); transfer.items.add(new File([blob], 'Clipboard.png', { type: 'image/png' }));
  document.dispatchEvent(new ClipboardEvent('paste', { clipboardData: transfer, bubbles: true, cancelable: true }));
  check('Pasting an image from the page opens screenshot capture', document.querySelector('#upload-dialog').open && state.uploadQueue.length === 1);
  const chooser = document.querySelector('#upload-files').accept;
  check('Chooser includes Mac raster formats', chooser.includes('image/*') && chooser.includes('.heic') && chooser.includes('.tiff'), chooser);
  document.querySelectorAll('dialog[open]').forEach(n => n.close());
  state.uploadQueue = [];
  return results;
}
