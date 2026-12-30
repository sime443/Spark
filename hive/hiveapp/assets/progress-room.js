const room = document.querySelector('#hive-progress');
if (room) {
  const main=room.closest('main');
  const snapshot=JSON.parse(document.getElementById('hive-progress-data').textContent);
  if (snapshot.goals.some(g=>g.id===snapshot.goal)) {
    try {
      if (new URLSearchParams(location.search).get('galaxy') === 'live') {
        const {enterGalaxy} = await import('./live-galaxy.js');
        enterGalaxy(main,snapshot);
      } else {
        const {mountWorkspace} = await import('/nectar/views/workspace.js');
        mountWorkspace(main,snapshot);
        const links=main.querySelectorAll('.spark-exchange-link, .spark-observer-link');
        main.querySelector('#workspace .ws-title')?.append(...links);
        main.querySelectorAll(':scope > :not(#workspace)').forEach(n=>n.remove());
      }
    } catch (error) {
      main.classList.remove('workspace-on');
      document.getElementById('workspace')?.remove();
      const notice = document.createElement('p');
      notice.setAttribute('role','alert');
      notice.textContent = 'The interactive view could not load. The task list below is a snapshot.';
      main.prepend(notice);
      console.error('Workspace unavailable',error);
    }
  }
}
