/* 작업자 전용 페이지 실기능 JS (UC-18, UC-19, UC-22) */

function toggleUnavailTimeFields() {
  const typeEl = document.getElementById('unavail-type');
  const row = document.getElementById('unavail-time-row');
  if (typeEl && row) {
    row.style.display = typeEl.value === 'time_range' ? 'flex' : 'none';
  }
}

async function changeOwnPassword() {
  const current_password = prompt('현재 비밀번호를 입력하세요:');
  if (current_password === null) return;
  const new_password = prompt('새 비밀번호를 입력하세요 (4자 이상):');
  if (new_password === null) return;
  if (new_password.length < 4) return showToast('새 비밀번호는 4자 이상이어야 합니다.');

  const res = await fetch('/api/worker/password', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ current_password, new_password }),
  });
  const data = await res.json();
  if (!data.ok) return showToast(data.error || '비밀번호 변경에 실패했습니다.');
  showToast(data.message);
}

async function createUnavailableSchedule() {
  const target_date = document.getElementById('unavail-date')?.value;
  const is_all_day = document.getElementById('unavail-type')?.value === 'all_day';
  const start_time = document.getElementById('unavail-start')?.value;
  const end_time = document.getElementById('unavail-end')?.value;
  const reason = document.getElementById('unavail-reason')?.value;

  const res = await fetch('/api/worker/unavailable', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ target_date, is_all_day, start_time, end_time, reason }),
  });
  const data = await res.json();
  if (!data.ok) return showToast(data.error || '불가 일정 등록에 실패했습니다.');
  showToast(data.message);
  setTimeout(() => location.reload(), 600);
}

async function deleteUnavailableSchedule(unavailableId) {
  if (!confirm('이 작업 불가 일정을 삭제하고 근무 가능 상태로 복구할까요?')) return;
  const res = await fetch(`/api/worker/unavailable/${unavailableId}`, {
    method: 'DELETE',
  });
  const data = await res.json();
  if (!data.ok) return showToast(data.error || '삭제에 실패했습니다.');
  showToast(data.message);
  setTimeout(() => location.reload(), 600);
}

document.addEventListener('DOMContentLoaded', () => {
  // 배정 작업 통합 필터 (상태 + 날짜 + 주소/예약번호 검색)
  const filterBtns = document.querySelectorAll('[data-job-filter]');
  const jobCards = document.querySelectorAll('[data-job-card]');
  const dateFilter = document.getElementById('worker-filter-date');
  const queryFilter = document.getElementById('worker-filter-query');
  const resetBtn = document.getElementById('worker-filter-reset');
  const emptyBox = document.getElementById('worker-empty-box');
  let activeStatus = 'ALL';

  function applyWorkerJobFilters() {
    const dateVal = (dateFilter?.value || '').trim();
    const query = (queryFilter?.value || '').trim().toLowerCase();
    let visible = 0;

    jobCards.forEach((card) => {
      const matchStatus = activeStatus === 'ALL' || card.dataset.jobStatus === activeStatus;
      const matchDate = !dateVal || card.dataset.jobDate === dateVal;
      const matchQuery = !query || (card.dataset.jobSearch || '').toLowerCase().includes(query);
      const show = matchStatus && matchDate && matchQuery;
      card.style.display = show ? 'block' : 'none';
      if (show) visible += 1;
    });

    if (emptyBox && jobCards.length > 0) {
      emptyBox.style.display = visible === 0 ? 'block' : 'none';
    }
  }

  filterBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      activeStatus = btn.dataset.jobFilter;
      filterBtns.forEach((b) => {
        b.classList.toggle('btn-primary', b === btn);
        b.classList.toggle('btn-outline', b !== btn);
      });
      applyWorkerJobFilters();
    });
  });

  if (dateFilter) dateFilter.addEventListener('change', applyWorkerJobFilters);
  if (queryFilter) queryFilter.addEventListener('input', applyWorkerJobFilters);
  if (resetBtn) {
    resetBtn.addEventListener('click', () => {
      activeStatus = 'ALL';
      if (dateFilter) dateFilter.value = '';
      if (queryFilter) queryFilter.value = '';
      filterBtns.forEach((b) => {
        const isAll = b.dataset.jobFilter === 'ALL';
        b.classList.toggle('btn-primary', isAll);
        b.classList.toggle('btn-outline', !isAll);
      });
      applyWorkerJobFilters();
    });
  }

  // 작업 완료 처리 (작업 후 사진 필수)
  document.querySelectorAll('form[data-complete-form]').forEach((form) => {
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const resNo = form.dataset.completeForm;
      const fd = new FormData(form);
      const res = await fetch(`/api/worker/jobs/${encodeURIComponent(resNo)}/complete`, {
        method: 'POST',
        body: fd,
      });
      const data = await res.json();
      if (!data.ok) return showToast(data.error || '작업 완료 처리에 실패했습니다.');
      showToast(data.message);
      setTimeout(() => location.reload(), 700);
    });
  });

  // 완료 후 작업 후 사진 보완 수정
  document.querySelectorAll('form[data-reupload-form]').forEach((form) => {
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const resNo = form.dataset.reuploadForm;
      const fd = new FormData(form);
      const res = await fetch(`/api/worker/jobs/${encodeURIComponent(resNo)}/after-photo`, {
        method: 'POST',
        body: fd,
      });
      const data = await res.json();
      if (!data.ok) return showToast(data.error || '사진 보완에 실패했습니다.');
      showToast(data.message);
      setTimeout(() => location.reload(), 700);
    });
  });

  // 완료 후 현장 특이사항 수정
  document.querySelectorAll('form[data-note-form]').forEach((form) => {
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const resNo = form.dataset.noteForm;
      const work_note = form.querySelector('input[name="work_note"]')?.value || '';
      const res = await fetch(`/api/worker/jobs/${encodeURIComponent(resNo)}/note`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ work_note }),
      });
      const data = await res.json();
      if (!data.ok) return showToast(data.error || '특이사항 저장에 실패했습니다.');
      showToast(data.message);
    });
  });
});
