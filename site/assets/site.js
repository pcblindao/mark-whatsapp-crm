const WHATS_DEMO = '5511970530923';
const makeWhatsUrl = (text) => `https://wa.me/${WHATS_DEMO}?text=${encodeURIComponent(text)}`;
document.querySelectorAll('[data-whats-text]').forEach((link) => { link.href = makeWhatsUrl(link.dataset.whatsText); });
const supportLink = document.createElement('a');
supportLink.className = 'support-float';
supportLink.href = makeWhatsUrl('Ol\u00e1, preciso de suporte no Mark CRM');
supportLink.target = '_blank'; supportLink.rel = 'noopener';
supportLink.setAttribute('aria-label', 'Falar com o suporte no WhatsApp');
supportLink.innerHTML = '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M20 11.7a8 8 0 0 1-11.7 7L4 20l1.3-4.2A8 8 0 1 1 20 11.7Z" stroke="currentColor" stroke-width="1.7"/><path d="M9.1 8.2c.6 2 1.9 3.3 4.2 4.2l1.4-1 2 1.1-.4 1.7c-.2.6-.8.9-1.4.8-4.4-.8-7.6-4-8.4-8.3-.1-.7.2-1.2.8-1.5l1.7-.5 1.1 2-1 1.5Z" fill="currentColor"/></svg>';
document.body.append(supportLink);
const signupSection = document.getElementById('comece');
if (signupSection && 'IntersectionObserver' in window) {
 const signupContactObserver = new IntersectionObserver(([entry]) => {
  document.body.classList.toggle('cadastro-visivel', entry.isIntersecting);
 }, { threshold: 0.01 });
 signupContactObserver.observe(signupSection);
}
const menuButton = document.querySelector('.menu-toggle'); const menu = document.getElementById('menu-principal');
if (menuButton && menu) {
 const setMenu = (open) => { menu.classList.toggle('open', open); menuButton.setAttribute('aria-expanded', String(open)); menuButton.setAttribute('aria-label', open ? 'Fechar menu' : 'Abrir menu'); };
 menuButton.addEventListener('click', () => setMenu(menuButton.getAttribute('aria-expanded') !== 'true'));
 menu.addEventListener('click', (event) => { if (event.target.closest('a')) setMenu(false); });
 document.addEventListener('keydown', (event) => { if (event.key === 'Escape') setMenu(false); });
 window.addEventListener('resize', () => { if (window.innerWidth > 800) setMenu(false); });
}
const quantities = { whatsapp: 0, storage: 0 }; const brl = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
document.querySelectorAll('[data-counter]').forEach((button) => button.addEventListener('click', () => {
 const type = button.dataset.counter; quantities[type] = Math.max(0, quantities[type] + Number(button.dataset.change));
 document.getElementById(`${type}-count`).value = quantities[type];
 document.getElementById('plan-total').textContent = brl.format(97 + quantities.whatsapp * 47 + quantities.storage * 29.9);
}));
document.querySelectorAll('[data-video-id] .play').forEach((button) => button.addEventListener('click', () => {
 const frame = button.closest('[data-video-id]'); const iframe = document.createElement('iframe');
 iframe.src = `https://www.youtube-nocookie.com/embed/${frame.dataset.videoId}?autoplay=1`;
 iframe.title = button.getAttribute('aria-label').replace(/^Assistir: /, '');
 iframe.allow = 'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share';
 iframe.referrerPolicy = 'strict-origin-when-cross-origin'; iframe.allowFullscreen = true; frame.replaceChildren(iframe);
}));
