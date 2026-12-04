/**
 * MUSICA / Musicavibe - Core Interactive Script
 * Shared across all pages: Navbar, Mobile Drawer, Reveal on Scroll, Accordions, Visualizer.
 */

document.addEventListener('DOMContentLoaded', () => {
  // ----------------------------------------------------
  // 1. Mobile Navigation Toggle
  // ----------------------------------------------------
  const navToggle = document.getElementById('nav-toggle');
  const navMenu = document.getElementById('nav-menu');

  if (navToggle && navMenu) {
    navToggle.addEventListener('click', () => {
      const isOpen = navMenu.classList.contains('open');
      if (isOpen) {
        navMenu.classList.remove('open');
        navToggle.setAttribute('aria-expanded', 'false');
      } else {
        navMenu.classList.add('open');
        navToggle.setAttribute('aria-expanded', 'true');
      }
    });

    // Close menu when clicking outside
    document.addEventListener('click', (e) => {
      if (!navToggle.contains(e.target) && !navMenu.contains(e.target)) {
        navMenu.classList.remove('open');
        navToggle.setAttribute('aria-expanded', 'false');
      }
    });

    // Close menu when clicking a link
    navMenu.querySelectorAll('.nav-link').forEach(link => {
      link.addEventListener('click', () => {
        navMenu.classList.remove('open');
        navToggle.setAttribute('aria-expanded', 'false');
      });
    });
  }

  // ----------------------------------------------------
  // 2. Navbar Scroll Glass State
  // ----------------------------------------------------
  const siteHeader = document.querySelector('.site-header');
  if (siteHeader) {
    window.addEventListener('scroll', () => {
      if (window.scrollY > 20) {
        siteHeader.classList.add('scrolled');
      } else {
        siteHeader.classList.remove('scrolled');
      }
    }, { passive: true });
  }

  // ----------------------------------------------------
  // 3. Scroll Reveal Animations (Intersection Observer)
  // ----------------------------------------------------
  const revealElements = document.querySelectorAll('.reveal');
  if (revealElements.length > 0 && 'IntersectionObserver' in window) {
    document.documentElement.classList.add('reveal-animations');
    const revealObserver = new IntersectionObserver((entries, observer) => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          entry.target.classList.add('active');
          observer.unobserve(entry.target);
        }
      });
    }, {
      rootMargin: '0px 0px -50px 0px',
      threshold: 0.1
    });

    revealElements.forEach(el => revealObserver.observe(el));
  } else {
    // Fallback if IntersectionObserver is not supported
    revealElements.forEach(el => el.classList.add('active'));
  }

  // ----------------------------------------------------
  // 4. Interactive FAQ Accordion
  // ----------------------------------------------------
  const faqItems = document.querySelectorAll('.faq-item');
  faqItems.forEach(item => {
    const questionBtn = item.querySelector('.faq-question');
    if (questionBtn) {
      questionBtn.addEventListener('click', () => {
        const isOpen = item.classList.contains('active');
        // Close other items for a clean single-open accordion (or allow multiple)
        faqItems.forEach(other => {
          if (other !== item) {
            other.classList.remove('active');
            const otherBtn = other.querySelector('.faq-question');
            if (otherBtn) otherBtn.setAttribute('aria-expanded', 'false');
          }
        });

        if (isOpen) {
          item.classList.remove('active');
          questionBtn.setAttribute('aria-expanded', 'false');
        } else {
          item.classList.add('active');
          questionBtn.setAttribute('aria-expanded', 'true');
        }
      });
    }
  });

  // ----------------------------------------------------
  // 5. Hero Waveform / Audio Canvas Animation (Home Page)
  // ----------------------------------------------------
  const waveCanvas = document.getElementById('hero-wave-canvas');
  if (waveCanvas) {
    const ctx = waveCanvas.getContext('2d');
    let animationFrameId;
    let width = 0;
    let height = 0;
    let step = 0;

    function resizeCanvas() {
      if (!waveCanvas.parentElement) return;
      width = waveCanvas.width = waveCanvas.parentElement.clientWidth;
      height = waveCanvas.height = 140;
    }

    window.addEventListener('resize', resizeCanvas, { passive: true });
    resizeCanvas();

    function drawWave() {
      if (!ctx || width === 0) return;
      ctx.clearRect(0, 0, width, height);

      step += 0.035;

      const numLines = 4;
      const colors = [
        'rgba(139, 92, 246, 0.55)', // purple
        'rgba(6, 182, 212, 0.65)',  // cyan
        'rgba(56, 189, 248, 0.45)', // blue
        'rgba(236, 72, 153, 0.4)'   // pink
      ];

      for (let j = 0; j < numLines; j++) {
        ctx.beginPath();
        ctx.lineWidth = j === 1 ? 2.5 : 1.5;
        ctx.strokeStyle = colors[j];

        const freq = 0.008 + j * 0.003;
        const amp = 24 + j * 6;
        const speedOffset = step * (1 + j * 0.25);

        for (let x = 0; x < width; x += 3) {
          // Envelope dampening at left and right edges
          const envelope = Math.sin((x / width) * Math.PI);
          const y = (height / 2) + Math.sin(x * freq + speedOffset) * amp * envelope + Math.cos(x * 0.02 - speedOffset * 0.5) * 8 * envelope;

          if (x === 0) {
            ctx.moveTo(x, y);
          } else {
            ctx.lineTo(x, y);
          }
        }
        ctx.stroke();
      }

      animationFrameId = requestAnimationFrame(drawWave);
    }

    drawWave();

    // Clean up if page is unloaded
    window.addEventListener('beforeunload', () => {
      if (animationFrameId) cancelAnimationFrame(animationFrameId);
    });
  }
});

