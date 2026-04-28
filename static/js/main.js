// RTB Foods — Main JavaScript

document.addEventListener('DOMContentLoaded', function () {

  // ── Mobile Nav Toggle ──────────────────────────────────────
  const hamburger = document.getElementById('hamburger');
  const navLinks  = document.getElementById('nav-links');

  if (hamburger && navLinks) {
    hamburger.addEventListener('click', () => {
      navLinks.classList.toggle('open');
      hamburger.classList.toggle('active');
    });

    // Close nav on outside click
    document.addEventListener('click', (e) => {
      if (!hamburger.contains(e.target) && !navLinks.contains(e.target)) {
        navLinks.classList.remove('open');
        hamburger.classList.remove('active');
      }
    });
  }

  // ── Auto-dismiss Flash Messages ────────────────────────────
  const flashes = document.querySelectorAll('.flash');
  flashes.forEach(flash => {
    const closeBtn = flash.querySelector('.flash-close');
    if (closeBtn) {
      closeBtn.addEventListener('click', () => dismissFlash(flash));
    }
    setTimeout(() => dismissFlash(flash), 5000);
  });

  function dismissFlash(el) {
    el.style.transition = 'opacity 0.35s ease, transform 0.35s ease';
    el.style.opacity = '0';
    el.style.transform = 'translateX(120%)';
    setTimeout(() => el.remove(), 380);
  }

  // ── Variant Selection (Product Detail) ────────────────────
  const variantRadios = document.querySelectorAll('.variant-option');
  const priceDisplay  = document.getElementById('selected-price');

  if (variantRadios.length > 0) {
    // Select first variant by default
    variantRadios[0].checked = true;
    updatePrice();

    variantRadios.forEach(radio => {
      radio.addEventListener('change', updatePrice);
    });

    function updatePrice() {
      const checked = document.querySelector('.variant-option:checked');
      if (checked && priceDisplay) {
        const price = checked.dataset.price;
        const stock = parseInt(checked.dataset.stock);
        priceDisplay.textContent = '₹' + parseFloat(price).toFixed(2);

        const stockInfo = document.getElementById('stock-info');
        if (stockInfo) {
          if (stock === 0) {
            stockInfo.textContent = 'Out of stock';
            stockInfo.style.color = 'var(--red)';
          } else if (stock <= 10) {
            stockInfo.textContent = `Only ${stock} left!`;
            stockInfo.style.color = 'var(--amber)';
          } else {
            stockInfo.textContent = 'In stock';
            stockInfo.style.color = 'var(--green)';
          }
        }
      }
    }
  }

  // ── Quantity Stepper ───────────────────────────────────────
  const qtyInput  = document.getElementById('qty-input');
  const qtyMinus  = document.getElementById('qty-minus');
  const qtyPlus   = document.getElementById('qty-plus');

  if (qtyInput && qtyMinus && qtyPlus) {
    qtyMinus.addEventListener('click', () => {
      let val = parseInt(qtyInput.value) || 1;
      if (val > 1) qtyInput.value = val - 1;
    });

    qtyPlus.addEventListener('click', () => {
      let val = parseInt(qtyInput.value) || 1;
      const max = parseInt(qtyInput.max) || 999;
      if (val < max) qtyInput.value = val + 1;
    });
  }

  // ── File Input Label Update ────────────────────────────────
  const fileInputs = document.querySelectorAll('input[type="file"]');
  fileInputs.forEach(input => {
    input.addEventListener('change', function () {
      const label = document.getElementById(this.id + '-label');
      if (label && this.files.length > 0) {
        label.textContent = this.files[0].name;
      }
    });
  });

  // ── Animate cards on scroll ────────────────────────────────
  const cards = document.querySelectorAll('.product-card, .stat-card, .order-card');
  if ('IntersectionObserver' in window) {
    const observer = new IntersectionObserver(entries => {
      entries.forEach((entry, i) => {
        if (entry.isIntersecting) {
          setTimeout(() => {
            entry.target.style.opacity = '1';
            entry.target.style.transform = 'translateY(0)';
          }, i * 60);
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.1 });

    cards.forEach(card => {
      card.style.opacity = '0';
      card.style.transform = 'translateY(20px)';
      card.style.transition = 'opacity 0.45s ease, transform 0.45s ease, box-shadow 0.25s ease';
      observer.observe(card);
    });
  }

  // ── Admin: Product image preview ───────────────────────────
  const productImageInput = document.getElementById('product-image-input');
  const imagePreview      = document.getElementById('image-preview');

  if (productImageInput && imagePreview) {
    productImageInput.addEventListener('change', function () {
      const file = this.files[0];
      if (file) {
        const reader = new FileReader();
        reader.onload = e => {
          imagePreview.src = e.target.result;
          imagePreview.style.display = 'block';
        };
        reader.readAsDataURL(file);
      }
    });
  }

  // ── Smooth anchor scroll ───────────────────────────────────
  document.querySelectorAll('a[href^="#"]').forEach(anchor => {
    anchor.addEventListener('click', function (e) {
      const target = document.querySelector(this.getAttribute('href'));
      if (target) {
        e.preventDefault();
        target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    });
  });

  // ── Cart: ripple on button click ───────────────────────────
  document.querySelectorAll('.btn').forEach(btn => {
    btn.addEventListener('click', function (e) {
      const ripple = document.createElement('span');
      ripple.style.cssText = `
        position:absolute;width:8px;height:8px;
        background:rgba(255,255,255,0.5);border-radius:50%;
        transform:scale(1);animation:ripple 0.4s ease-out;
        left:${e.offsetX - 4}px;top:${e.offsetY - 4}px;
        pointer-events:none;
      `;
      if (this.style.position !== 'relative') this.style.position = 'relative';
      this.appendChild(ripple);
      setTimeout(() => ripple.remove(), 500);
    });
  });

});

// CSS for ripple (injected)
(function() {
  const style = document.createElement('style');
  style.textContent = '@keyframes ripple{0%{transform:scale(1);opacity:1}100%{transform:scale(20);opacity:0}}';
  document.head.appendChild(style);
})();
