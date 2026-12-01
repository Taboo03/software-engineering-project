function showToast(message) {
  let toast = document.getElementById('app-toast');
  if (!toast) {
    toast = document.createElement('div');
    toast.id = 'app-toast';
    toast.className = 'toast';
    document.body.appendChild(toast);
  }
  toast.textContent = message;
  toast.classList.add('show');
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => {
    toast.classList.remove('show');
  }, 2600);
}

document.addEventListener('DOMContentLoaded', () => {
  // 관리자 사이드바 탭 전환
  const adminBtns = document.querySelectorAll('.admin-menu-btn[data-tab]');
  const adminPanels = document.querySelectorAll('.admin-tab-panel');
  adminBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      const target = btn.dataset.tab;
      adminBtns.forEach((b) => b.classList.toggle('active', b === btn));
      adminPanels.forEach((p) => p.classList.toggle('active', p.id === target));
    });
  });

  // 작업자 페이지 탭 전환
  const workerTabs = document.querySelectorAll('.pill-tab[data-tab]');
  const workerPanels = document.querySelectorAll('.worker-tab-panel');
  workerTabs.forEach((btn) => {
    btn.addEventListener('click', () => {
      const target = btn.dataset.tab;
      workerTabs.forEach((b) => b.classList.toggle('active', b === btn));
      workerPanels.forEach((p) => {
        p.style.display = p.id === target ? 'block' : 'none';
      });
    });
  });

  // 시간 슬롯 선택 (고객 예약 화면)
  const slotBtns = document.querySelectorAll('.slot-btn:not(:disabled)');
  slotBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      slotBtns.forEach((b) => b.classList.remove('selected'));
      btn.classList.add('selected');
      const hiddenInput = document.getElementById('selected-time');
      if (hiddenInput) hiddenInput.value = btn.dataset.time;
    });
  });

  // 사진 파일 선택 미리보기
  document.querySelectorAll('input[type="file"][data-preview]').forEach((input) => {
    input.addEventListener('change', (e) => {
      const file = e.target.files[0];
      const img = document.getElementById(input.dataset.preview);
      if (file && img) {
        img.src = URL.createObjectURL(file);
        img.style.display = 'block';
      }
    });
  });
});
