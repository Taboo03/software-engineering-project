// 사용자 입력값을 innerHTML에 넣기 전 HTML 이스케이프 (저장형 XSS 방지)
function esc(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/* 관리자 대시보드 실기능 JS (UC-09 ~ UC-16, UC-21) */
let currentResNo = null;

async function apiJson(url, method = 'GET', body = null) {
  const opts = { method, headers: {} };
  if (body !== null) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(url, opts);
  const data = await res.json();
  return { status: res.status, data };
}

// 0. 관리자 예약 검색·필터링
function filterAdminReservations() {
  const status = document.getElementById('res-filter-status')?.value || 'ALL';
  const dateVal = (document.getElementById('res-filter-date')?.value || '').trim();
  const query = (document.getElementById('res-filter-query')?.value || '').trim().toLowerCase();

  const rows = document.querySelectorAll('tr[data-res-row]');
  let visibleCount = 0;
  rows.forEach((tr) => {
    const matchStatus = status === 'ALL' || tr.dataset.status === status;
    const matchDate = !dateVal || tr.dataset.date === dateVal;
    const matchQuery = !query || (tr.dataset.search || '').toLowerCase().includes(query);
    const show = matchStatus && matchDate && matchQuery;
    tr.style.display = show ? '' : 'none';
    if (show) visibleCount += 1;
  });

  const countEl = document.getElementById('res-filter-count');
  if (countEl) countEl.textContent = `총 ${visibleCount}건`;
  const emptyRow = document.getElementById('res-empty-row');
  if (emptyRow) emptyRow.style.display = visibleCount === 0 ? '' : 'none';
}

function resetAdminReservationFilters() {
  const s = document.getElementById('res-filter-status');
  const d = document.getElementById('res-filter-date');
  const q = document.getElementById('res-filter-query');
  if (s) s.value = 'ALL';
  if (d) d.value = '';
  if (q) q.value = '';
  filterAdminReservations();
}

// 1. 예약 상세 / 확정 / 수정 / 취소
async function openReservationModal(resNo) {
  currentResNo = resNo;
  const { data } = await apiJson(`/api/admin/reservations/${encodeURIComponent(resNo)}`);
  if (!data.ok) return showToast(data.error);

  const r = data.reservation;
  const panel = document.getElementById('res-detail-panel');
  document.getElementById('rd-title').textContent = `예약 상세 · ${r.reservation_number} (${r.status})`;
  document.getElementById('rd-meta').innerHTML =
    `<strong>${esc(r.customer_name)}</strong> (${esc(r.phone)}) · ${esc(r.address)} · 화장실 ${esc(r.bathroom_count)}개<br>` +
    `요청사항: ${esc(r.customer_request || '없음')} / 작업 특이사항: ${esc(r.work_note || '없음')}`;

  const photoBox = document.getElementById('rd-photos');
  const beforeHtml = r.before_photos.length
    ? `<img src="${esc(r.before_photos[0])}" style="width:100%;border-radius:10px;border:1px solid var(--border);" alt="작업 전" />`
    : `<div style="padding:20px;background:#f8fafc;border-radius:10px;text-align:center;">작업 전 사진 없음</div>`;
  const afterHtml = r.after_photos.length
    ? `<img src="${esc(r.after_photos[0])}" style="width:100%;border-radius:10px;border:1px solid #bfdbfe;" alt="작업 후" />`
    : `<div style="padding:20px;background:#f8fafc;border-radius:10px;text-align:center;">작업 후 사진 없음</div>`;
  photoBox.innerHTML = beforeHtml + afterHtml;

  document.getElementById('rd-date').value = r.reserved_date;
  document.getElementById('rd-time').value = r.reserved_time;
  document.getElementById('rd-amount').value = r.amount || 30000;
  document.getElementById('rd-notice').value = r.admin_notice || '';

  const workerSel = document.getElementById('rd-worker');
  workerSel.innerHTML = '<option value="">-- 배정 가능 작업자 선택 --</option>';
  (data.available_workers || []).forEach((w) => {
    const opt = document.createElement('option');
    opt.value = w.worker_id;
    opt.textContent = `${w.name} (${w.login_id})`;
    if (r.assigned_worker_id === w.worker_id) opt.selected = true;
    workerSel.appendChild(opt);
  });

  document.getElementById('rd-confirm-btn').style.display = r.status === 'PENDING' ? 'inline-flex' : 'none';
  document.getElementById('rd-cancel-btn').style.display =
    r.status === 'PENDING' || r.status === 'CONFIRMED' ? 'inline-flex' : 'none';

  panel.style.display = 'block';
  panel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

async function submitConfirmReservation() {
  if (!currentResNo) return;
  const final_amount = document.getElementById('rd-amount').value;
  const worker_id = document.getElementById('rd-worker').value;
  const admin_notice = document.getElementById('rd-notice').value;
  const { data } = await apiJson(
    `/api/admin/reservations/${encodeURIComponent(currentResNo)}/confirm`,
    'POST',
    { final_amount, worker_id, admin_notice }
  );
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  setTimeout(() => location.reload(), 700);
}

async function submitUpdateReservation() {
  if (!currentResNo) return;
  const payload = {
    reserved_date: document.getElementById('rd-date').value,
    reserved_time: document.getElementById('rd-time').value,
    final_amount: document.getElementById('rd-amount').value,
    worker_id: document.getElementById('rd-worker').value,
    admin_notice: document.getElementById('rd-notice').value,
  };
  const { data } = await apiJson(
    `/api/admin/reservations/${encodeURIComponent(currentResNo)}`,
    'PUT',
    payload
  );
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  setTimeout(() => location.reload(), 700);
}

async function submitAdminCancelReservation() {
  if (!currentResNo || !confirm(`예약(${currentResNo})을 취소하고 고객에게 취소 알림을 발송할까요?`)) return;
  const { data } = await apiJson(
    `/api/admin/reservations/${encodeURIComponent(currentResNo)}/cancel`,
    'POST'
  );
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  setTimeout(() => location.reload(), 700);
}

// 2. 작업자 관리
async function submitCreateWorker() {
  const name = document.getElementById('new-worker-name').value.trim();
  const login_id = document.getElementById('new-worker-id').value.trim();
  const password = document.getElementById('new-worker-pw').value;
  const { data } = await apiJson('/api/admin/workers', 'POST', { name, login_id, password });
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  setTimeout(() => location.reload(), 600);
}

async function toggleWorkerActive(workerId, nextActive) {
  const { data } = await apiJson(`/api/admin/workers/${workerId}`, 'PUT', { is_active: nextActive });
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  setTimeout(() => location.reload(), 600);
}

async function changeWorkerPassword(workerId, name) {
  const newPassword = prompt(`'${name}' 작업자의 새 비밀번호를 입력하세요 (4자 이상):`);
  if (newPassword === null) return;
  if (newPassword.length < 4) return showToast('비밀번호는 4자 이상이어야 합니다.');
  const { data } = await apiJson(`/api/admin/workers/${workerId}`, 'PUT', { password: newPassword });
  if (!data.ok) return showToast(data.error);
  showToast(`'${name}' 작업자의 비밀번호가 변경되었습니다.`);
}

async function deleteWorker(workerId, name) {
  if (!confirm(`작업자 '${name}' 계정을 삭제할까요? (기존 예약의 담당자 이름은 보존됩니다.)`)) return;
  const { data } = await apiJson(`/api/admin/workers/${workerId}`, 'DELETE');
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  setTimeout(() => location.reload(), 600);
}

// 3. 영업 일정 월간 캘린더 및 차단 시간 관리
let calYear = null;
let calMonth = null;

function _todayStr() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
}

async function renderScheduleCalendar() {
  const grid = document.getElementById('schedule-calendar-grid');
  const titleEl = document.getElementById('cal-month-title');
  const dateInput = document.getElementById('sched-date');
  if (!grid || !dateInput) return;

  const selectedDate = dateInput.value || _todayStr();
  if (!calYear || !calMonth) {
    const [y, m] = selectedDate.split('-').map(Number);
    calYear = y;
    calMonth = m;
  }

  titleEl.textContent = `${calYear}년 ${calMonth}월`;
  const { data } = await apiJson(`/api/admin/schedule/month?year=${calYear}&month=${calMonth}`);
  if (!data.ok) return;

  const daysMap = data.days || {};
  const firstDay = new Date(calYear, calMonth - 1, 1).getDay();
  const daysInMonth = new Date(calYear, calMonth, 0).getDate();
  const todayIso = _todayStr();

  grid.innerHTML = '';
  for (let i = 0; i < firstDay; i++) {
    const empty = document.createElement('div');
    empty.className = 'cal-cell empty';
    grid.appendChild(empty);
  }

  for (let d = 1; d <= daysInMonth; d++) {
    const iso = `${calYear}-${String(calMonth).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
    const info = daysMap[iso];
    const cell = document.createElement('button');
    cell.type = 'button';
    cell.className = 'cal-cell';
    if (iso === selectedDate) cell.classList.add('selected');
    if (info && info.is_closed_all_day) cell.classList.add('closed');

    let hoursHtml = '';
    const chips = [];
    if (!info || !info.open_time) {
      chips.push('<span class="cal-chip cal-chip-none">미설정</span>');
    } else if (info.is_closed_all_day) {
      chips.push('<span class="cal-chip cal-chip-closed">휴무</span>');
    } else {
      hoursHtml = `<div class="cal-hours">${info.open_time}~${info.close_time}</div>`;
    }

    if (info && info.reservation_count > 0) {
      chips.push(`<span class="cal-chip cal-chip-res">예약 ${info.reservation_count}</span>`);
    }
    if (info && info.block_count > 0) {
      chips.push(`<span class="cal-chip cal-chip-blk">차단 ${info.block_count}</span>`);
    }

    cell.innerHTML =
      `<div class="cal-day-num"><span>${d}</span>${iso === todayIso ? '<span class="cal-today-dot">오늘</span>' : ''}</div>` +
      hoursHtml +
      `<div class="cal-chips">${chips.join('')}</div>`;

    cell.addEventListener('click', () => selectCalendarDate(iso));
    grid.appendChild(cell);
  }
}

function moveCalendarMonth(delta) {
  calMonth += delta;
  if (calMonth < 1) {
    calMonth = 12;
    calYear -= 1;
  } else if (calMonth > 12) {
    calMonth = 1;
    calYear += 1;
  }
  renderScheduleCalendar();
}

function jumpToTodayCalendar() {
  const todayIso = _todayStr();
  const [y, m] = todayIso.split('-').map(Number);
  calYear = y;
  calMonth = m;
  selectCalendarDate(todayIso);
}

function selectCalendarDate(isoDate) {
  const dateInput = document.getElementById('sched-date');
  const badge = document.getElementById('selected-date-badge');
  if (dateInput) dateInput.value = isoDate;
  if (badge) badge.textContent = isoDate;
  const [y, m] = isoDate.split('-').map(Number);
  calYear = y;
  calMonth = m;
  renderScheduleCalendar();
  loadAdminSchedule();
}

async function loadAdminSchedule() {
  const dateEl = document.getElementById('sched-date');
  if (!dateEl) return;
  const badge = document.getElementById('selected-date-badge');
  if (badge) badge.textContent = dateEl.value;

  const { data } = await apiJson(`/api/admin/schedule?date=${encodeURIComponent(dateEl.value)}`);
  if (!data.ok) return;

  if (data.schedule) {
    document.getElementById('sched-open').value = data.schedule.open_time;
    document.getElementById('sched-close').value = data.schedule.close_time;
    document.getElementById('sched-interval').value = data.schedule.slot_interval_minutes;
    document.getElementById('sched-closed').checked = !!data.schedule.is_closed_all_day;
  } else {
    document.getElementById('sched-open').value = '09:00';
    document.getElementById('sched-close').value = '20:00';
    document.getElementById('sched-interval').value = '120';
    document.getElementById('sched-closed').checked = false;
  }

  const blockBox = document.getElementById('block-list');
  if (!data.blocks.length) {
    blockBox.textContent = '등록된 수동 차단 시간이 없습니다.';
  } else {
    blockBox.innerHTML = data.blocks
      .map(
        (b) =>
          `<div class="list-row"><span><strong>${b.start_time} ~ ${b.end_time}</strong> (${esc(b.reason || '사유 없음')})</span>` +
          `<button class="btn btn-danger-soft btn-sm" onclick="deleteBlockedSlot(${b.block_id})">해제</button></div>`
      )
      .join('');
  }

  const intBox = document.getElementById('integrated-schedule');
  intBox.innerHTML = data.integrated_workers
    .map((w) => {
      const unavHtml = w.unavailable.length
        ? w.unavailable
            .map((u) => {
              const timeLabel = u.is_all_day ? '종일 불가' : `${u.start_time}~${u.end_time} 불가`;
              const reasonLabel = u.reason ? ` (${esc(u.reason)})` : '';
              return (
                `<span style="display:inline-flex;align-items:center;gap:4px;background:#fef3c7;color:#92400e;padding:3px 8px;border-radius:8px;margin:2px 4px 2px 0;font-size:12px;">` +
                `${timeLabel}${reasonLabel}` +
                `<button type="button" style="border:none;background:transparent;color:#1d4ed8;font-weight:700;cursor:pointer;font-size:11px;" onclick="adminEditWorkerUnavailable(${u.unavailable_id}, '${u.target_date}', ${u.is_all_day ? 'true' : 'false'}, '${u.start_time || ''}', '${u.end_time || ''}', '${esc((u.reason || '').replace(/['\\]/g, ''))}')">수정</button>` +
                `<button type="button" style="border:none;background:transparent;color:#b91c1c;font-weight:700;cursor:pointer;font-size:11px;" onclick="adminDeleteWorkerUnavailable(${u.unavailable_id})">삭제</button>` +
                `</span>`
              );
            })
            .join('')
        : '<span style="color:var(--text-muted);">불가 일정 없음</span>';
      const asgn = w.assigned.length
        ? w.assigned.map((a) => `${a.reserved_time} ${a.reservation_number}`).join(', ')
        : '배정 예약 없음';
      return `<div class="list-row"><div style="width:100%;"><strong>${esc(w.name)}</strong> (${w.is_active ? '활성' : '비활성'})<div style="margin:4px 0;">불가: ${unavHtml}</div><div>배정: ${asgn}</div></div></div>`;
    })
    .join('');
}

async function adminCreateWorkerUnavailable() {
  const worker_id = Number(document.getElementById('admin-unav-worker')?.value || 0);
  const target_date = document.getElementById('sched-date')?.value;
  const is_all_day = document.getElementById('admin-unav-type')?.value === 'all';
  const start_time = document.getElementById('admin-unav-start')?.value;
  const end_time = document.getElementById('admin-unav-end')?.value;
  const reason = document.getElementById('admin-unav-reason')?.value || '';
  const { data } = await apiJson('/api/admin/unavailable', 'POST', {
    worker_id,
    target_date,
    is_all_day,
    start_time,
    end_time,
    reason,
  });
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  renderScheduleCalendar();
  loadAdminSchedule();
}

async function adminEditWorkerUnavailable(id, curDate, curAllDay, curStart, curEnd, curReason) {
  const newDate = prompt('변경할 날짜 (YYYY-MM-DD):', curDate);
  if (newDate === null) return;
  const timeInput = prompt('종일 불가면 빈칸(또는 "종일"), 시간대 불가면 "HH:MM-HH:MM" 형식으로 입력:', curAllDay ? '종일' : `${curStart}-${curEnd}`);
  if (timeInput === null) return;
  const newReason = prompt('불가 사유:', curReason);
  if (newReason === null) return;

  const trimmed = timeInput.trim();
  let is_all_day = true;
  let start_time = null;
  let end_time = null;
  if (trimmed && trimmed !== '종일' && trimmed.includes('-')) {
    is_all_day = false;
    [start_time, end_time] = trimmed.split('-').map((s) => s.trim());
  }

  const { data } = await apiJson(`/api/admin/unavailable/${id}`, 'PUT', {
    target_date: newDate.trim(),
    is_all_day,
    start_time,
    end_time,
    reason: newReason.trim(),
  });
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  renderScheduleCalendar();
  loadAdminSchedule();
}

async function adminDeleteWorkerUnavailable(id) {
  if (!confirm('이 작업자의 불가 일정을 삭제(근무 가능 상태로 복구)할까요?')) return;
  const { data } = await apiJson(`/api/admin/unavailable/${id}`, 'DELETE');
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  renderScheduleCalendar();
  loadAdminSchedule();
}

async function saveAdminSchedule() {
  const payload = {
    target_date: document.getElementById('sched-date').value,
    open_time: document.getElementById('sched-open').value,
    close_time: document.getElementById('sched-close').value,
    slot_interval_minutes: Number(document.getElementById('sched-interval').value),
    is_closed_all_day: document.getElementById('sched-closed').checked,
  };
  const { data } = await apiJson('/api/admin/schedule', 'POST', payload);
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  renderScheduleCalendar();
  loadAdminSchedule();
}

async function deleteAdminSchedule() {
  const targetDate = document.getElementById('sched-date').value;
  if (!confirm(`${targetDate} 영업 일정을 삭제(미설정 상태로 초기화)할까요?`)) return;
  const { data } = await apiJson(`/api/admin/schedule/${encodeURIComponent(targetDate)}`, 'DELETE');
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  renderScheduleCalendar();
  loadAdminSchedule();
}

async function addBlockedSlot() {
  const payload = {
    target_date: document.getElementById('sched-date').value,
    start_time: document.getElementById('block-start').value,
    end_time: document.getElementById('block-end').value,
    reason: document.getElementById('block-reason').value,
  };
  const { data } = await apiJson('/api/admin/schedule/block', 'POST', payload);
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  renderScheduleCalendar();
  loadAdminSchedule();
}

async function deleteBlockedSlot(blockId) {
  const { data } = await apiJson(`/api/admin/schedule/block/${blockId}`, 'DELETE');
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  renderScheduleCalendar();
  loadAdminSchedule();
}

// 4. 결제 & 지출
async function updatePayment(resNo, status) {
  const { data } = await apiJson(`/api/admin/payments/${encodeURIComponent(resNo)}`, 'PUT', {
    payment_status: status,
  });
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  setTimeout(() => location.reload(), 600);
}

async function createExpense() {
  const payload = {
    expense_date: document.getElementById('exp-date').value,
    category: document.getElementById('exp-category').value,
    amount: document.getElementById('exp-amount').value,
    memo: document.getElementById('exp-memo').value,
  };
  const { data } = await apiJson('/api/admin/expenses', 'POST', payload);
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  setTimeout(() => location.reload(), 600);
}

async function deleteExpense(expenseId) {
  if (!confirm('지출 내역을 삭제할까요?')) return;
  const { data } = await apiJson(`/api/admin/expenses/${expenseId}`, 'DELETE');
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  setTimeout(() => location.reload(), 600);
}

// 5. 통계 조회
async function loadStatistics() {
  const start = document.getElementById('stat-start')?.value;
  const end = document.getElementById('stat-end')?.value;
  if (!start || !end) return;
  const { data } = await apiJson(`/api/admin/statistics?start=${start}&end=${end}`);
  if (!data.ok) return showToast(data.error);

  document.getElementById('stat-result').innerHTML = `
    <div class="kpi-card"><div class="kpi-label">총 예약 건수</div><div class="kpi-value">${data.total_reservations}건</div>
      <div style="font-size:12px;color:var(--text-secondary);margin-top:4px;">대기 ${data.by_status.PENDING} · 확정 ${data.by_status.CONFIRMED} · 완료 ${data.by_status.COMPLETED} · 취소 ${data.by_status.CANCELLED}</div></div>
    <div class="kpi-card"><div class="kpi-label">순 매출 (환불 차감)</div><div class="kpi-value" style="color:var(--primary);">${data.net_revenue.toLocaleString()}원</div></div>
    <div class="kpi-card"><div class="kpi-label">운영 지출</div><div class="kpi-value" style="color:var(--amber-text);">${data.expense_total.toLocaleString()}원</div></div>
    <div class="kpi-card"><div class="kpi-label">순수익</div><div class="kpi-value" style="color:var(--green-text);">${data.net_profit.toLocaleString()}원</div></div>
  `;
}

// 6. 리뷰 관리
async function saveReviewReply(reviewId) {
  const reply = document.getElementById(`reply-input-${reviewId}`).value;
  const { data } = await apiJson(`/api/admin/reviews/${reviewId}/reply`, 'PUT', { admin_reply: reply });
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  setTimeout(() => location.reload(), 600);
}

async function toggleReplyVisibility(reviewId, isHidden) {
  const { data } = await apiJson(`/api/admin/reviews/${reviewId}/reply-visibility`, 'POST', {
    is_hidden: isHidden,
  });
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  setTimeout(() => location.reload(), 600);
}

async function hideReview(reviewId) {
  const reason = prompt('규정 위반 비공개 처리 사유를 입력하세요 (필수):');
  if (reason === null) return;
  const { data } = await apiJson(`/api/admin/reviews/${reviewId}/hide`, 'POST', { reason });
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  setTimeout(() => location.reload(), 600);
}

async function unhideReview(reviewId) {
  const { data } = await apiJson(`/api/admin/reviews/${reviewId}/unhide`, 'POST');
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  setTimeout(() => location.reload(), 600);
}

async function deleteReviewByAdmin(reviewId) {
  const reason = prompt('규정 위반 삭제 사유를 입력하세요 (이력에 영구 보존됩니다):');
  if (reason === null) return;
  const { data } = await apiJson(`/api/admin/reviews/${reviewId}`, 'DELETE', { reason });
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
  setTimeout(() => location.reload(), 600);
}

// 7. 알림 테스트 모드 전환
async function changeNotificationMode(mode) {
  const { data } = await apiJson('/api/admin/settings/notification-mode', 'PUT', { mode });
  if (!data.ok) return showToast(data.error);
  showToast(data.message);
}

document.addEventListener('DOMContentLoaded', () => {
  renderScheduleCalendar();
  loadAdminSchedule();
  loadStatistics();
});
