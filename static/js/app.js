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
  }, 3200);
}

// 공통 휴대전화 본인인증 위젯 (UC-20)
function initPhoneAuthWidgets() {
  document.querySelectorAll('[data-phone-auth]').forEach((box) => {
    const phoneInput = box.querySelector('[data-auth-phone]');
    const reqBtn = box.querySelector('[data-auth-request]');
    const codeInput = box.querySelector('[data-auth-code]');
    const verifyBtn = box.querySelector('[data-auth-verify]');
    const hintBox = box.querySelector('[data-auth-hint]');
    let currentSessionId = '';

    if (reqBtn) {
      reqBtn.addEventListener('click', async () => {
        const phone = (phoneInput?.value || '').trim();
        const res = await fetch('/api/auth/request-code', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ phone }),
        });
        const data = await res.json();
        if (!data.ok) {
          showToast(data.error || '인증번호 요청에 실패했습니다.');
          return;
        }
        currentSessionId = data.session_id;
        showToast(data.message);
        if (hintBox && data.demo_code) {
          hintBox.style.display = 'block';
          hintBox.textContent = `발송된 인증번호: ${data.demo_code} (테스트용 안내)`;
        }
      });
    }

    if (verifyBtn) {
      verifyBtn.addEventListener('click', async () => {
        const code = (codeInput?.value || '').trim();
        const res = await fetch('/api/auth/verify-code', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ session_id: currentSessionId, code }),
        });
        const data = await res.json();
        if (!data.ok) {
          showToast(data.error || '인증에 실패했습니다.');
          return;
        }
        showToast(data.message);
        if (box.dataset.noReload === '1') {
          box.innerHTML =
            `<h2 class="section-title">1. 휴대전화 본인인증</h2>` +
            `<div style="background:var(--green-bg);color:var(--green-text);padding:12px 14px;border-radius:10px;font-size:13px;font-weight:600;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">` +
            `<span>✓ 인증 완료: ${data.phone} (잔여 ${data.remaining_minutes}분)</span>` +
            `<button type="button" class="btn btn-outline btn-sm" onclick="fetch('/api/auth/logout',{method:'POST'}).then(()=>location.reload())">번호 변경</button>` +
            `</div>`;
        } else {
          setTimeout(() => window.location.reload(), 600);
        }
      });
    }
  });
}

// 카카오 우편번호 주소 검색
function openAddressSearch() {
  const baseInput = document.getElementById('address_base');
  const detailInput = document.getElementById('address_detail');
  const PostcodeCtor =
    (typeof kakao !== 'undefined' && kakao.Postcode) ||
    (typeof daum !== 'undefined' && daum.Postcode);

  if (!PostcodeCtor) {
    if (baseInput) {
      baseInput.readOnly = false;
      baseInput.style.background = '#ffffff';
      baseInput.focus();
    }
    showToast('주소 검색 창을 불러올 수 없어 직접 입력 모드로 전환했습니다.');
    return;
  }
  new PostcodeCtor({
    oncomplete: function (data) {
      let addr = data.roadAddress || data.jibunAddress || '';
      if (data.buildingName && data.apartment === 'Y') {
        addr += ` (${data.buildingName})`;
      }
      if (baseInput) baseInput.value = addr;
      if (detailInput) detailInput.focus();
    },
  }).open();
}

// 고객 예약 신청 화면: 날짜별 슬롯 실시간 로드 + FormData 제출 (UC-01)
function initReservationForm() {
  const form = document.getElementById('reservation-form');
  const dateInput = document.getElementById('reserved_date');
  const slotGrid = document.getElementById('slot-grid');
  const selectedTimeInput = document.getElementById('selected-time');
  const successBox = document.getElementById('reservation-success-box');
  const issuedNoEl = document.getElementById('issued-reservation-number');

  if (!form || !dateInput || !slotGrid) return;

  async function loadSlots(targetDate) {
    slotGrid.innerHTML =
      '<div style="grid-column:1/-1;font-size:13px;color:var(--text-secondary);padding:12px 0;">예약 가능 시간을 조회하는 중...</div>';
    selectedTimeInput.value = '';
    try {
      const res = await fetch(`/api/schedule/slots?date=${encodeURIComponent(targetDate)}`);
      const data = await res.json();
      if (!data.is_open || !data.slots || data.slots.length === 0) {
        slotGrid.innerHTML = `<div style="grid-column:1/-1;font-size:13px;color:var(--red-text);background:var(--red-bg);padding:12px;border-radius:10px;">${data.reason || '예약 가능한 시간대가 없습니다.'}</div>`;
        return;
      }

      slotGrid.innerHTML = '';
      data.slots.forEach((slot) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'slot-btn';
        btn.dataset.time = slot.time;
        if (!slot.available) {
          btn.disabled = true;
          btn.textContent = slot.is_blocked
            ? `${slot.time} (차단)`
            : `${slot.time} (마감)`;
        } else {
          btn.textContent = `${slot.time} (잔여 ${slot.remaining})`;
          btn.addEventListener('click', () => {
            slotGrid.querySelectorAll('.slot-btn').forEach((b) => b.classList.remove('selected'));
            btn.classList.add('selected');
            selectedTimeInput.value = slot.time;
          });
        }
        slotGrid.appendChild(btn);
      });
    } catch {
      slotGrid.innerHTML =
        '<div style="grid-column:1/-1;font-size:13px;color:var(--red-text);">시간대 조회 중 오류가 발생했습니다.</div>';
    }
  }

  loadSlots(dateInput.value);
  dateInput.addEventListener('change', () => loadSlots(dateInput.value));

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!selectedTimeInput.value) {
      showToast('희망 예약 시간대를 선택해주세요.');
      return;
    }
    const baseAddr = (document.getElementById('address_base')?.value || '').trim();
    const detailAddr = (document.getElementById('address_detail')?.value || '').trim();
    if (!baseAddr) {
      showToast('주소 검색으로 청소할 주소를 입력해주세요.');
      openAddressSearch();
      return;
    }
    const hiddenAddr = document.getElementById('address');
    if (hiddenAddr) {
      hiddenAddr.value = detailAddr ? `${baseAddr} ${detailAddr}` : baseAddr;
    }
    const fd = new FormData(form);
    const res = await fetch('/api/reservations', {
      method: 'POST',
      body: fd,
    });
    const data = await res.json();
    if (!data.ok) {
      showToast(data.error || '예약 신청에 실패했습니다.');
      if (data.code === 'SLOT_FULL') {
        // 기존 입력 정보는 유지한 채 시간대 목록만 갱신
        loadSlots(dateInput.value);
      }
      return;
    }
    form.style.display = 'none';
    if (issuedNoEl) issuedNoEl.textContent = data.reservation_number;
    if (successBox) successBox.style.display = 'flex';
    showToast(data.message);
  });
}

// 고객 예약 취소 버튼 (UC-03)
function initCustomerCancelButtons() {
  document.querySelectorAll('[data-cancel-reservation]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const resNo = btn.dataset.cancelReservation;
      const status = btn.dataset.cancelStatus || '';
      const confirmMsg =
        status === 'CONFIRMED'
          ? `확정된 예약(${resNo})을 정말 취소하시겠습니까?\n\n※ 예약 확정 후 취소 시 방문 일정에 따라 취소 수수료가 발생할 수 있으며, 결제 완료 건은 '환불 대기' 상태로 전환됩니다.`
          : `예약(${resNo})을 정말 취소하시겠습니까?`;
      if (!confirm(confirmMsg)) return;
      const res = await fetch(`/api/reservations/${encodeURIComponent(resNo)}/cancel`, {
        method: 'POST',
      });
      const data = await res.json();
      if (!data.ok) {
        showToast(data.error || '예약 취소에 실패했습니다.');
        return;
      }
      showToast(data.message);
      setTimeout(() => window.location.reload(), 700);
    });
  });
}

// 고객 리뷰 등록·수정·삭제 (UC-05)
function initCustomerReviewForms() {
  document.querySelectorAll('[data-review-form]').forEach((box) => {
    const resNo = box.dataset.reviewForm;
    const hasReview = box.dataset.hasReview === '1';
    const ratingEl = box.querySelector('[data-review-rating]');
    const contentEl = box.querySelector('[data-review-content]');
    const submitBtn = box.querySelector('[data-review-save]');
    const deleteBtn = box.querySelector('[data-review-delete]');

    if (submitBtn) {
      submitBtn.addEventListener('click', async () => {
        const res = await fetch(`/api/reservations/${encodeURIComponent(resNo)}/review`, {
          method: hasReview ? 'PUT' : 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            rating: Number(ratingEl?.value || 5),
            content: (contentEl?.value || '').trim(),
          }),
        });
        const data = await res.json();
        if (!data.ok) {
          showToast(data.error || '리뷰 저장에 실패했습니다.');
          return;
        }
        showToast(data.message);
        setTimeout(() => window.location.reload(), 600);
      });
    }

    if (deleteBtn) {
      deleteBtn.addEventListener('click', async () => {
        if (!confirm('작성한 리뷰를 삭제하시겠습니까?')) return;
        const res = await fetch(`/api/reservations/${encodeURIComponent(resNo)}/review`, {
          method: 'DELETE',
        });
        const data = await res.json();
        if (!data.ok) {
          showToast(data.error || '리뷰 삭제에 실패했습니다.');
          return;
        }
        showToast(data.message);
        setTimeout(() => window.location.reload(), 600);
      });
    }
  });
}

document.addEventListener('DOMContentLoaded', () => {
  initPhoneAuthWidgets();
  initReservationForm();
  initCustomerCancelButtons();
  initCustomerReviewForms();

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
