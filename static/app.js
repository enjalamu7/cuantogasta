(function () {
  var fmt = function (x) { return x.toLocaleString('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: x < 1 ? 3 : 2 }) + ' €'; };
  var num = function (f, n) { var el = f.elements[n]; return el ? parseFloat(String(el.value).replace(',', '.')) || 0 : 0; };

  // ---- Hora actual: resalta la barra y pone el precio de "ahora" en la cabecera (solo si la página es de hoy)
  var p = {};
  new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Madrid', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', hour12: false })
    .formatToParts(new Date()).forEach(function (x) { p[x.type] = x.value; });
  var hoy = p.year + '-' + p.month + '-' + p.day, hora = parseInt(p.hour, 10) % 24;
  var NIVEL = { bajo: '🟢 Barata', medio: '🟠 Normal', alto: '🔴 Cara' };

  // ---- Gráfico: al tocar / pasar por una barra, su detalle aparece arriba
  document.querySelectorAll('.grafico').forEach(function (g) {
    var det = g.querySelector('.det'), barras = g.querySelectorAll('.b');
    var elegir = function (b) {
      barras.forEach(function (x) { x.classList.toggle('sel', x === b); });
      var h = +b.dataset.hora, dos = function (n) { return (n < 10 ? '0' : '') + n; };
      var esAhora = g.dataset.fecha === hoy && h === hora;
      det.querySelector('.det-h').textContent = dos(h) + ':00 – ' + dos((h + 1) % 24) + ':00' + (esAhora ? ' · ahora' : '');
      det.querySelector('.det-p').textContent = b.dataset.sin;
      det.querySelector('.det-c').textContent = b.dataset.con;
      var n = det.querySelector('.det-n'); n.className = 'det-n ' + b.dataset.nivel; n.textContent = NIVEL[b.dataset.nivel];
    };
    barras.forEach(function (b) {
      b.addEventListener('click', function () { elegir(b); });
      b.addEventListener('mouseenter', function () { elegir(b); });
      b.addEventListener('focus', function () { elegir(b); });
    });
    // ¿Compensa esperar? En la página de hoy, compara ponerlo ahora con ponerlo en su franja barata
    if (g.dataset.fecha === hoy) {
      var precio = function (h) { var b = barras[h]; return b ? parseFloat(b.dataset.sin.replace(',', '.')) : null; };
      var IMP = 1.0511269632 * 1.21;
      g.querySelector('.esp-ref').textContent = 'frente a ponerlo ahora';
      g.querySelectorAll('.esp').forEach(function (r) {
        var n = +r.dataset.n, ini = +r.dataset.ini, suma = 0, k = 0;
        for (var h = hora; h < Math.min(hora + n, barras.length); h++) { suma += precio(h); k++; }
        var ahora = suma / k, ahorro = +r.dataset.kwh * (ahora - +r.dataset.mejor) * IMP;
        var a = r.querySelector('.esp-a');
        if (hora >= ini + n) {
          a.innerHTML = '<strong>—</strong><small>la franja ya pasó</small>';
        } else if (ahorro < 0.01 || (hora >= ini && hora < ini + n)) {
          a.innerHTML = '<strong>✅ Ahora</strong><small>es buen momento</small>'; r.classList.add('ya');
        } else {
          a.innerHTML = '<strong>' + fmt(ahorro) + '</strong><small>si esperas a las ' + ini + ' h</small>';
        }
      });
    }

    // Deslizar el dedo o el ratón por el gráfico
    var svg = g.querySelector('svg');
    var porX = function (e) {
      var r = svg.getBoundingClientRect(), i = Math.floor((e.clientX - r.left) / r.width * barras.length);
      if (i >= 0 && i < barras.length) elegir(barras[i]);
    };
    svg.addEventListener('pointerdown', porX);
    svg.addEventListener('pointermove', function (e) { if (e.pointerType !== 'mouse' || e.buttons === 0) porX(e); });
    var actual = g.dataset.fecha === hoy && g.querySelector('.b[data-hora="' + hora + '"]');
    if (actual) { actual.classList.add('ahora'); elegir(actual); }
    else elegir(Array.prototype.reduce.call(barras, function (m, b) {
      return parseFloat(b.dataset.sin.replace(',', '.')) < parseFloat(m.dataset.sin.replace(',', '.')) ? b : m; }));
  });

  // ---- Cabecera: precio de ahora
  var hero = document.querySelector('.hero[data-fecha="' + hoy + '"]');
  var celda = document.querySelector('.grafico[data-fecha="' + hoy + '"] .b[data-hora="' + hora + '"]');
  if (hero && celda) {
    var nivel = celda.dataset.nivel;
    hero.classList.add('nivel-' + nivel);
    hero.querySelector('.ahora-precio').textContent = celda.dataset.sin;
    hero.querySelector('.ahora-imp').textContent = celda.dataset.con + ' € con impuestos';
    hero.querySelector('.ahora-lab').textContent = '⏱️ Ahora mismo · de ' + hora + ' a ' + ((hora + 1) % 24) + ' h · ' + NIVEL[nivel];
    var cm = hero.querySelector('.chip-media'); if (cm) cm.hidden = false;
  }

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

  // ---- ¿PVPC o tarifa fija? (precios reales de los últimos días)
  document.querySelectorAll('form.calc-pf').forEach(function (f) {
    var D = JSON.parse(document.getElementById('datos-pf').textContent);
    var ver = f.querySelector('.veredicto'), graf = f.querySelector('.pf-graf');
    var pesos = function (tipo) {
      var w = D.perfil.map(function (x, h) {
        var k = 1;
        if (tipo === 'tarde' && h >= 17) k = 1.5;
        if (tipo === 'dia' && h >= 9 && h <= 17) k = 1.5;
        if (tipo === 'noche' && h <= 7) k = 2.2;
        return x * k;
      });
      var s = w.reduce(function (a, b) { return a + b; }, 0);
      return w.map(function (x) { return x / s; });
    };
    var calc = function () {
      var kwh = num(f, 'kwh'), fijo = num(f, 'fijo'), m = parseFloat(f.elements.mueve.value), w = pesos(f.elements.perfil.value);
      var porDia = D.precios.map(function (p) {
        var normal = p.reduce(function (a, x, h) { return a + x * w[h]; }, 0);
        var baratas = p.slice().sort(function (a, b) { return a - b; }).slice(0, 4);
        var barato = baratas.reduce(function (a, b) { return a + b; }, 0) / baratas.length;
        return ((1 - m) * normal + m * barato) * D.imp;
      });
      var media = porDia.reduce(function (a, b) { return a + b; }, 0) / porDia.length;
      var cP = kwh * media, cF = kwh * fijo * D.imp, dif = Math.abs(cP - cF);
      var gana = cP < cF ? 'el PVPC' : 'la tarifa fija';
      ver.innerHTML = '<div class="pf-res"><div' + (cP < cF ? ' class="gana"' : '') + '><span>PVPC</span><strong>' + fmt(cP) + '</strong><small>al mes</small></div>' +
        '<div' + (cF <= cP ? ' class="gana"' : '') + '><span>Tarifa fija</span><strong>' + fmt(cF) + '</strong><small>al mes</small></div></div>' +
        '<p class="pf-txt">🏆 En los últimos ' + porDia.length + ' días te habría salido más barato <b>' + gana + '</b>: ' + fmt(dif) + ' al mes (~' + fmt(dif * 12) + ' al año).' +
        (dif < 2 ? ' La diferencia es pequeña: elige lo que te dé más tranquilidad.' : '') + '</p>';
      var max = Math.max.apply(null, porDia.concat([fijo * D.imp])) * 1.1, n = porDia.length, an = 300 / n;
      var barras = porDia.map(function (v, i) {
        var h = v / max * 100;
        return '<rect x="' + (i * an + 0.6) + '" y="' + (100 - h) + '" width="' + (an - 1.2) + '" height="' + h + '" rx="1.2" fill="' + (v < fijo * D.imp ? '#22c55e' : '#ef4444') + '" opacity=".75"><title>' + D.dias[i] + ': ' + v.toFixed(3).replace('.', ',') + ' €/kWh</title></rect>';
      }).join('');
      var yF = 100 - fijo * D.imp / max * 100;
      graf.innerHTML = '<p class="plan-tit">Precio real que habrías pagado cada día <small>vs. tu tarifa fija (línea)</small></p>' +
        '<svg viewBox="0 0 300 100" preserveAspectRatio="none">' + barras + '<line x1="0" x2="300" y1="' + yF + '" y2="' + yF + '" stroke="#0f1a18" stroke-width="1.5" stroke-dasharray="4 3" vector-effect="non-scaling-stroke"/></svg>' +
        '<div class="leyenda"><span class="ley bajo"></span>Día más barato que tu fija<span class="ley alto"></span>Día más caro</div>';
    };
    f.addEventListener('input', calc); f.addEventListener('change', calc); calc();
  });
})();
