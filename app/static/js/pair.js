document.querySelector('form').onsubmit = async (e) => {
  e.preventDefault();
  const input = document.querySelector('input');
  try {
    const res = await fetch('/api/pair', { method: 'POST', body: input.value.trim() });
    input.value = '';
    if (res.ok) location.replace('/home.html');
    else document.querySelector('[role=status]').textContent = 'Check the code in the local runtime and try again.';
  } catch { document.querySelector('[role=status]').textContent = 'The local application is unavailable.'; }
};
