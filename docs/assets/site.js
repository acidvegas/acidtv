// acidtv - Developed by acidvegas (https://github.com/acidvegas/acidtv)
// site.js - smooth scrolling, scroll animations, the screensaver gallery and the remote on the project site

const SAVER_CLIPS = ['synthwave', 'matrix', 'metaballs', 'spiral', 'warp', 'plasma', 'julia', 'feedback', 'spiro', 'particles', 'scope', 'stamp'];
const SAVER_MODES = ['bounce', 'stamp', 'vortex', 'tunnel', 'plasma', 'kaleido', 'warp', 'swarm', 'matrix', 'spiro', 'feedback', 'julia', 'moire', 'spiral', 'wavetext', 'vhs', 'synthwave', 'torus', 'particles', 'metaballs', 'scope', 'ansi', 'ansistamp', 'ansiscroll'];
const REMOTE_TOUR = ['up', 'right', 'right', 'down', 'ok', 'back', 'left', 'down', 'ok', 'back'];
const motion      = !matchMedia('(prefers-reduced-motion: reduce)').matches;

// Copy buttons on code blocks and the install terminal
for (const pre of document.querySelectorAll('.docs article pre')) {
	const button = Object.assign(document.createElement('button'), {className: 'copy', textContent: 'Copy'});
	pre.append(button);
}
document.addEventListener('click', event => {
	const button = event.target.closest('.copy');
	if (!button)
		return;
	const text = button.dataset.copy || button.parentElement.querySelector('code').innerText;
	navigator.clipboard.writeText(text).then(() => {
		button.textContent = 'Copied';
		setTimeout(() => button.textContent = 'Copy', 1500);
	});
});

// Card spotlight follows the pointer
document.addEventListener('pointermove', event => {
	const card = event.target.closest('.card');
	if (!card)
		return;
	const box = card.getBoundingClientRect();
	card.style.setProperty('--mx', `${event.clientX - box.left}px`);
	card.style.setProperty('--my', `${event.clientY - box.top}px`);
});

// Videos only play while on screen
const videos = new IntersectionObserver(entries => {
	for (const entry of entries) {
		if (entry.isIntersecting) {
			entry.target.preload = 'auto';
			entry.target.play().catch(() => {});
		} else {
			entry.target.pause();
		}
	}
}, {rootMargin: '200px'});

// Screensaver gallery and mode list
const track = document.getElementById('saver-track');
if (track) {
	for (const name of [...SAVER_CLIPS, ...SAVER_CLIPS]) // Twice, so the marquee loops without a seam
		track.insertAdjacentHTML('beforeend', `<div class="saver-card"><video src="assets/media/saver-${name}.mp4" poster="assets/media/saver-${name}.jpg" muted loop playsinline preload="none"></video><span>${name}</span></div>`);
	document.getElementById('saver-modes').innerHTML = SAVER_MODES.map(name => `<span>${name}</span>`).join('');
}
document.querySelectorAll('video').forEach(video => videos.observe(video));

// Remote: light up the buttons like someone is using it
const press = document.getElementById('press');
if (press) {
	let step = 0;
	setInterval(() => {
		const key = REMOTE_TOUR[step++ % REMOTE_TOUR.length];
		const el  = document.querySelector(`.btn-shape[data-key="${key}"]`);
		el.classList.add('lit');
		press.textContent = key.toUpperCase();
		setTimeout(() => el.classList.remove('lit'), 450);
	}, 900);
}

// Docs: highlight the section being read
const toc = document.querySelectorAll('.docs aside a[href^="#"]');
if (toc.length) {
	const spy = new IntersectionObserver(entries => {
		for (const entry of entries)
			if (entry.isIntersecting)
				toc.forEach(link => link.classList.toggle('active', link.getAttribute('href') === `#${entry.target.id}`));
	}, {rootMargin: '-20% 0px -70% 0px'});
	document.querySelectorAll('.docs article h2[id], .docs article h3[id]').forEach(heading => spy.observe(heading));
}

// Smooth scrolling and scroll animations, skipped when the libraries did not load or motion is turned off
if (window.gsap && window.ScrollTrigger && window.Lenis && motion) {
	document.documentElement.classList.add('js');
	gsap.registerPlugin(ScrollTrigger);

	const lenis = new Lenis({lerp: 0.1});
	lenis.on('scroll', ScrollTrigger.update);
	gsap.ticker.add(time => lenis.raf(time * 1000));
	gsap.ticker.lagSmoothing(0);

	document.addEventListener('click', event => {
		const link = event.target.closest('a[href^="#"]');
		if (link && link.getAttribute('href').length > 1) {
			event.preventDefault();
			lenis.scrollTo(link.getAttribute('href'), {offset: -90});
			history.replaceState(null, '', link.getAttribute('href'));
		}
	});

	addEventListener('load', () => ScrollTrigger.refresh()); // Fonts and media change the layout after the first measure
	document.fonts.ready.then(() => ScrollTrigger.refresh());

	for (const el of document.querySelectorAll('.reveal'))
		gsap.to(el, {opacity: 1, y: 0, duration: 1, ease: 'power3.out', scrollTrigger: {trigger: el, start: 'top 90%'}});

	const tv = document.getElementById('hero-tv');
	if (tv) {
		gsap.fromTo(tv, {rotateX: 24, scale: 0.86, y: 40}, {rotateX: 0, scale: 1, y: 0, ease: 'none', scrollTrigger: {trigger: tv, start: 'top 95%', end: 'center 55%', scrub: true}});
		const stage = tv.parentElement;
		stage.addEventListener('pointermove', event => {
			const box = stage.getBoundingClientRect();
			gsap.to(tv, {rotateY: ((event.clientX - box.left) / box.width - 0.5) * 8, duration: 0.8, ease: 'power2.out'});
		});
		stage.addEventListener('pointerleave', () => gsap.to(tv, {rotateY: 0, duration: 0.8}));
	}

	for (const stat of document.querySelectorAll('[data-count]')) {
		const value = {n: 0};
		gsap.to(value, {n: Number(stat.dataset.count), duration: 1.6, ease: 'power2.out', scrollTrigger: {trigger: stat, start: 'top 90%'}, onUpdate: () => stat.textContent = Math.round(value.n)});
	}
}
