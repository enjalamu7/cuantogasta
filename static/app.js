(function () {
  var fmt = function (x) { return x.toLocaleString('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: x < 1 ? 3 : 2 }) + ' €'; };
  var num = function (f, n) { var el = f.elements[n]; return el ? parseFloat(String(el.value).replace(',', '.')) || 0 : 0; };

  // ---- Hora actual: resalta la barra y pone el precio de "ahora" en la cabecera (solo si la página es de hoy)
  var p = {};
  new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Madrid', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', hour12: false })
    .formatToParts(new Date()).forEach(function (x) { p[x.type] = x.value; });
  var hoy = p.year + '-' + p.month + '-' + p.day, hora = parseInt(p.hour, 10) % 24;
  document.querySelectorAll('[data-fecha="' + hoy + '"] [data-hora="' + hora + '"]').forEach(function (el) { el.classList.add('ahora'); });
  var hero = document.querySelector('.hero[data-fecha="' + hoy + '"]');
  var celda = document.querySelector('.horas-grid[data-fecha="' + hoy + '"] [data-hora="' + hora + '"]');
  if (hero && celda) {
    var nivel = ['bajo', 'medio', 'alto'].filter(function (n) { return celda.classList.contains(n); })[0] || 'medio';
    hero.classList.add('nivel-' + nivel);
    hero.querySelector('.ahora-precio').textContent = celda.dataset.sin;
    hero.querySelector('.ahora-imp').textContent = parseFloat(celda.dataset.con.replace(',', '.')).toFixed(3).replace('.', ',') + ' € con impuestos';
    hero.querySelector('.ahora-lab').textContent = 'ahora (' + hora + '–' + ((hora + 1) % 24) + ' h) · ' +
      { bajo: 'barata 🟢', medio: 'normal 🟠', alto: 'cara 🔴' }[nivel];
  }

  // ---- Cuadrícula de horas: con / sin impuestos
  document.querySelectorAll('.preset.imp button').forEach(function (b) {
    b.addEventListener('click', function () {
      var card = b.closest('.horas-card');
      card.querySelectorAll('.preset.imp button').forEach(function (x) { x.classList.toggle('on', x === b); });
      card.querySelectorAll('.h').forEach(function (c) { c.querySelector('strong').textContent = c.dataset[b.dataset.ver]; });
    });
  });

  // ---- Botones de precio
  document.querySelectorAll('.preset button[data-precio]').forEach(function (b) {
    b.addEventListener('click', function () {
      var f = b.closest('form'); f.elements.precio.value = b.dataset.precio;
      f.querySelectorAll('.preset button').forEach(function (x) { x.classList.toggle('on', x === b); });
      f.dispatchEvent(new Event('input'));
    });
  });

  // ---- Calculadoras de aparato
  document.querySelectorAll('form.calc').forEach(function (f) {
    var out = f.querySelector('.res');
    var calc = function () {
      var precio = num(f, 'precio'), dia;
      if (f.dataset.modo === 'hora') dia = num(f, 'w') / 1000 * num(f, 'factor') / 100 * precio * num(f, 'horas');
      else if (f.dataset.modo === 'uso') dia = num(f, 'kwh') * precio * num(f, 'usos') / 7;
      else dia = num(f, 'kwh') * precio;
      out.innerHTML = [['Al día', dia], ['Al mes', dia * 30], ['Al año', dia * 365]]
        .map(function (r, i) { return '<div' + (i === 1 ? ' class="dest"' : '') + '><span>' + r[0] + '</span><strong>' + fmt(r[1]) + '</strong></div>'; }).join('');
    };
    var sel = f.elements.preset;
    if (sel) sel.addEventListener('change', function () { if (sel.value) { f.elements.w.value = sel.value; calc(); } });
    f.addEventListener('input', calc); calc();
  });

  // ---- Comparador de calefacción
  document.querySelectorAll('form.calc-cal').forEach(function (f) {
    var filas = f.querySelectorAll('.fila-cal');
    var calc = function () {
      var precio = num(f, 'precio'), horas = num(f, 'horas');
      var kw = num(f, 'm2') * num(f, 'ais') / 1000, termico = kw * 0.6 * horas;
      var kwhDia = { 'termico/3': termico / 3, termico: termico, directo: kw * horas, manta: 0.08 * horas };
      var vals = Array.prototype.map.call(filas, function (r) { return kwhDia[r.dataset.tipo] * precio * 30; });
      var max = Math.max.apply(null, vals), min = Math.min.apply(null, vals.slice(0, 4));
      filas.forEach(function (r, i) {
        r.querySelector('.barra').style.width = Math.max(3, vals[i] / max * 100) + '%';
        r.querySelector('.val').textContent = fmt(vals[i]);
        r.classList.toggle('mejor', vals[i] === min);
      });
    };
    f.addEventListener('input', calc); calc();
  });
})();
