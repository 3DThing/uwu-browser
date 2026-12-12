async function pulse(role) {
  await fetch("/start/"+role);
  const end=performance.now()+350;
  while (performance.now()<end) { /* bounded CPU marker for process attribution */ }
  await fetch("/end/"+role);
}
