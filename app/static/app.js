/* Secure DMS — UI interactions */

/* Password show/hide toggle */
function togglePassword(id, btn) {
  var input = document.getElementById(id);
  if (!input) return;
  var eyeOpen = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>';
  var eyeClosed = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"/><line x1="1" y1="1" x2="23" y2="23"/></svg>';
  if (input.type === 'password') {
    input.type = 'text';
    btn.innerHTML = eyeClosed;
  } else {
    input.type = 'password';
    btn.innerHTML = eyeOpen;
  }
}

/* Dropzone file upload */
(function() {
  var dz = document.getElementById('dropzone');
  var fi = document.getElementById('file');
  var fn = document.getElementById('file-name');
  if (!dz || !fi) return;
  fi.addEventListener('change', function() {
    if (fn) fn.textContent = fi.files.length ? fi.files[0].name : 'No file chosen';
  });
  dz.addEventListener('dragover', function(e) { e.preventDefault(); dz.classList.add('dragover'); });
  dz.addEventListener('dragleave', function() { dz.classList.remove('dragover'); });
  dz.addEventListener('drop', function(e) {
    e.preventDefault();
    dz.classList.remove('dragover');
    if (e.dataTransfer.files.length) {
      fi.files = e.dataTransfer.files;
      if (fn) fn.textContent = fi.files[0].name;
    }
  });
})();
