(function () {
  var KEY = 'recon_onboarded';
  var STEPS = [
    "This is a reconciliation tool. It pairs payments that should cancel out, and queues the ones that don't.",
    "Start on Batches. Each batch has an expected count and total. The control check compares them to what actually arrived.",
    "A batch that doesn't balance is stopped. Fix it at source, then reconcile.",
    "Anything that won't pair lands in the Queue. Work it oldest-SLA first, and write a note when you close it.",
  ];

  try {
    if (localStorage.getItem(KEY)) return;
  } catch (err) {
    return;
  }

  var step = 0;

  var backdrop = document.createElement('div');
  backdrop.className = 'onboard-backdrop';

  var card = document.createElement('div');
  card.className = 'onboard-card';
  card.setAttribute('role', 'dialog');
  card.setAttribute('aria-modal', 'false');
  card.setAttribute('aria-label', 'Welcome to recon-engine');

  var stepLine = document.createElement('p');
  stepLine.className = 'onboard-step';

  var body = document.createElement('p');
  body.className = 'onboard-body';

  var actions = document.createElement('div');
  actions.className = 'onboard-actions';

  var skip = document.createElement('button');
  skip.type = 'button';
  skip.className = 'ghost';
  skip.textContent = 'Skip';

  var next = document.createElement('button');
  next.type = 'button';

  actions.appendChild(skip);
  actions.appendChild(next);
  card.appendChild(stepLine);
  card.appendChild(body);
  card.appendChild(actions);
  backdrop.appendChild(card);

  function render() {
    stepLine.textContent = 'Step ' + (step + 1) + ' of ' + STEPS.length;
    body.textContent = STEPS[step];
    next.textContent = step === STEPS.length - 1 ? 'Done' : 'Next';
  }

  function close() {
    try {
      localStorage.setItem(KEY, '1');
    } catch (err) {}
    if (backdrop.parentNode) backdrop.parentNode.removeChild(backdrop);
    document.removeEventListener('keydown', onKey);
  }

  function onKey(e) {
    if (e.key === 'Escape') close();
  }

  next.addEventListener('click', function () {
    if (step === STEPS.length - 1) {
      close();
    } else {
      step += 1;
      render();
    }
  });
  skip.addEventListener('click', close);
  document.addEventListener('keydown', onKey);

  render();
  document.body.appendChild(backdrop);
})();
