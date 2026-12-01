/* 작업자 전용 페이지 실기능 JS (UC-18, UC-19, UC-22) */

function toggleUnavailTimeFields() {
  const typeEl = document.getElementById('unavail-type');
  const row = document.getElementById('unavail-time-row');
  if (typeEl && row) {
    row.style.display = typeEl.value === 'time_range' ? 'flex' : 'none';
  }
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
});
