const CHAT_STATUS = {
  suspicious: ['Cần thận trọng', 'warning'],
  not_enough_information: ['Chưa xác minh được', 'unknown'],
  no_obvious_signs: ['Chưa thấy dấu hiệu rõ', 'neutral']
};
const CHAT_REVIEW = {
  verified: 'Đã được nhân viên xác minh',
  unverified: 'Chưa xác minh',
  rejected: 'Đã bác bỏ',
  expired: 'Hết hiệu lực'
};

function chatProse(text) {
  return esc(String(text || '').replace(/(?:\\r)?\\n/g, '\n')).replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
}

function chatSource(source) {
  let url = null;
  try {
    const parsed = new URL(source.url);
    if (parsed.protocol === 'https:' && !parsed.username && !parsed.password) url = parsed.href;
  } catch {}
  const title = url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(source.title)} ↗</a>` : `<b>${esc(source.title)}</b>`;
  return `<li>${title}<small>Đối chiếu ${esc(formatDateTime(source.checked_at))}</small>${(source.records || []).map(record => `<p>${esc(CHAT_REVIEW[record.status] || record.status)} · ${formatCount(record.n_reports)} tin báo${record.scope === 'bank_unknown' ? ' · chưa rõ ngân hàng' : ''}</p>`).join('')}${source.kind === 'knowledge' && !source.records?.length ? '<p>Chưa có tin báo khớp. Điều này chưa chứng minh an toàn.</p>' : ''}</li>`;
}

function chatAnswer(answer) {
  const [label, tone] = CHAT_STATUS[answer.status] || CHAT_STATUS.not_enough_information;
  const list = (heading, items, ordered = false) => items?.length ? `<h4>${heading}</h4><${ordered ? 'ol' : 'ul'}>${items.map(item => `<li>${chatProse(item)}</li>`).join('')}</${ordered ? 'ol' : 'ul'}>` : '';
  return `<span class="chat-verdict ${tone}">${label}</span><p class="chat-prose">${chatProse(answer.message)}</p>
    ${list('Căn cứ đánh giá', answer.reasons)}${list('Bạn nên làm', answer.next_steps, true)}
    ${answer.follow_up ? `<p class="chat-follow-up">${esc(answer.follow_up)}</p>` : ''}
    ${list('Giới hạn cần lưu ý', answer.limitations)}
    ${answer.sources?.length ? `<details class="chat-sources"><summary>Nguồn đã đối chiếu · ${answer.sources.length}</summary><ul>${answer.sources.map(chatSource).join('')}</ul></details>` : ''}`;
}

function renderChat() {
  $('#chat-welcome').hidden = !!CHAT.turns.length;
  $('#chat-messages').innerHTML = CHAT.turns.map(turn => `<article class="chat-turn" data-request="${esc(turn.request_id)}">
    <div class="chat-user"><span>Bạn</span><p class="chat-prose">${esc(turn.message || '[Ảnh tin nhắn]')}</p>${turn.image_text ? `<details><summary>Nội dung đọc từ ảnh · cần đối chiếu lại</summary><p class="chat-prose">${esc(turn.image_text)}</p></details>` : ''}</div>
    ${turn.response ? `<div class="chat-assistant"><div class="chat-assistant-label"><img class="project-logo" src="../assets/brand/thien-la-logo-cf4276e4a5.png" width="20" height="20" alt="" decoding="async">THIÊN LA · TRỢ LÝ AI</div>${chatAnswer(turn.response)}<div class="chat-search-suggestions"></div></div>` : turn.status === 'failed' ? '<p class="chat-turn-error">Lượt hỏi chưa hoàn tất. Gửi lại nội dung để thử tiếp.</p>' : ''}</article>`).join('');
  CHAT.turns.forEach(turn => {
    const holder = document.querySelector(`[data-request="${CSS.escape(turn.request_id)}"] .chat-search-suggestions`);
    if (!holder) return;
    (turn.response?.search_entry_points || []).forEach(html => {
      const frame = document.createElement('iframe');
      frame.title = 'Gợi ý tìm kiếm từ Google';
      frame.setAttribute('sandbox', 'allow-popups allow-popups-to-escape-sandbox');
      frame.referrerPolicy = 'no-referrer';
      frame.srcdoc = html;
      holder.append(frame);
    });
  });
  $('#chat-messages').scrollTop = $('#chat-messages').scrollHeight;
}
