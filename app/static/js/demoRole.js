// The server authorizes one role at a time for the launcher-issued browser session.
function showDemoRole(session, beforeSwitch) {
  if (!session.demo || document.querySelector('.demo-role')) return;
  const group = document.createElement('div');
  group.className = 'demo-role';
  group.setAttribute('role', 'group');
  group.setAttribute('aria-label', 'Demonstration role');
  const feedback = document.createElement('span');
  feedback.setAttribute('role', 'status');
  feedback.className = 'demo-role-feedback';
  feedback.hidden = true;
  for (const [role, label] of [['operator','Curator'], ['learner','Learner']]) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = label;
    button.setAttribute('aria-pressed', String(session.role === role));
    button.onclick = async () => {
      if (session.role === role || group.inert) return;
      group.inert = true;
      try {
        if (beforeSwitch) await beforeSwitch();
        const result = await fetch('/api/demo/role', {
          method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({role})
        });
        if (!result.ok) throw Error('Could not change role. Reload this page and try again.');
        location.replace('/home.html');
      } catch (error) {
        feedback.textContent = error.message;
        feedback.hidden = false;
        group.inert = false;
      }
    };
    group.append(button);
  }
  const header = document.querySelector('.site-header');
  header.append(group);
  header.append(feedback);
}
