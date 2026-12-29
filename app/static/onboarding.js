(function () {
  var KEY = 'recon_onboarded';
  var STEPS = [
    "This is a reconciliation tool. It pairs payments that should cancel out, and queues the ones that don't.",
    "Start on Batches. Each batch has an expected count and total. The control check compares them to what actually arrived.",
    "A batch that doesn't balance is stopped. Fix it at source, then reconcile.",
    "Anything that won't pair lands in the Queue. Work it oldest-SLA first, and write a note when you close it.",
  ];

  try {
    // A tour in progress already explains the app, so never stack the welcome on top of it.
    if (localStorage.getItem(KEY) || sessionStorage.getItem('recon_tour') !== null) return;
  } catch (err) {
    return;
  }

  var step = 0;

  // Native modal dialog: centering, focus trap, backdrop and Escape come from the browser.
  var dialog = document.createElement('dialog');
  dialog.className = 'onboard';
  dialog.setAttribute('aria-label', 'Welcome to recon-engine');
  dialog.innerHTML =
    '<p class="onboard-step"></p><p class="onboard-body" aria-live="polite"></p>' +
    '<div class="onboard-actions"><button type="button" class="ghost">Skip</button>' +
    '<button type="button" class="primary" autofocus></button></div>';
  var next = dialog.querySelector('.primary');

  function render() {
    dialog.querySelector('.onboard-step').textContent = 'Step ' + (step + 1) + ' of ' + STEPS.length;
    dialog.querySelector('.onboard-body').textContent = STEPS[step];
    next.textContent = step === STEPS.length - 1 ? 'Done' : 'Next';
  }

  function close() {
    dialog.close();
  }

  next.addEventListener('click', function () {
    if (step === STEPS.length - 1) return close();
    step += 1;
    render();
  });
  dialog.querySelector('.ghost').addEventListener('click', close);
  dialog.addEventListener('close', function () {
    try {
      localStorage.setItem(KEY, '1');
    } catch (err) {}
    document.removeEventListener('recon:tour-start', close);
    dialog.remove();
  });
  document.addEventListener('recon:tour-start', close);

  render();
  document.body.appendChild(dialog);
  dialog.showModal();
})();
