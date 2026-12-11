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

  // ---- Placas solares: mismo modelo que generar.py (producción PVGIS x perfil de consumo, hora a hora)
  var DIAS_MES = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  var forma = function (lat, mes) {
    var n = DIAS_MES.slice(0, mes).reduce(function (a, b) { return a + b; }, 0) + 15;
    var decl = 23.44 * Math.PI / 180 * Math.sin(2 * Math.PI * (284 + n) / 365);
    var x = Math.max(-1, Math.min(1, -Math.tan(lat * Math.PI / 180) * Math.tan(decl)));
    var largo = 24 / Math.PI * Math.acos(x), med = (mes >= 3 && mes <= 9) ? 14.25 : 13.5;
    var ini = med - largo / 2, fin = med + largo / 2, f = [], s = 0;
    for (var h = 0; h < 24; h++) { var t = h + 0.5, v = (t > ini && t < fin) ? Math.pow(Math.sin(Math.PI * (t - ini) / largo), 2) : 0; f.push(v); s += v; }
    return f.map(function (v) { return v / (s || 1); });
  };
  var simular = function (S, p, consumo, kwp, compra, exc, costeKwp) {
    var auto = 0, prod = 0, ahorro = 0, meses = [];
    for (var m = 0; m < 12; m++) {
      var d = DIAS_MES[m], pm = p.m[m] * kwp, fo = forma(p.lat, m), am = 0;
      for (var h = 0; h < 24; h++) am += Math.min(pm / d * fo[h], consumo / 365 * S.perfil[h]);
      am *= d;
      var ex = pm - am, im = consumo / 365 * d - am;
      ahorro += am * compra + Math.min(ex * exc, im * compra / S.imp) * S.imp;
      auto += am; prod += pm; meses.push([pm, consumo / 365 * d]);
    }
    var coste = kwp * costeKwp, vida = 0;
    for (var a = 0; a < 25; a++) vida += Math.pow(0.995, a);
    return { prod: prod, auto: auto, ahorro: ahorro, coste: coste, anos: ahorro ? coste / ahorro : 99, neto: ahorro * vida - coste, meses: meses };
  };
  var eur0 = function (x) { return Math.round(x).toLocaleString('es-ES') + ' €'; };
  var unDec = function (x) { return x.toLocaleString('es-ES', { minimumFractionDigits: 1, maximumFractionDigits: 1 }); };
  var ds = document.getElementById('datos-sol');
  var S = ds ? JSON.parse(ds.textContent) : null;

  document.querySelectorAll('form.calc-sol').forEach(function (f) {
    var out = f.querySelector('.sol-res'), tocado = false;
    f.elements.kwp.addEventListener('input', function () { tocado = true; });
    var calc = function (e) {
      var p = S.p[f.elements.prov.value], consumo = num(f, 'consumo');
      if (!tocado || (e && (e.target.name === 'prov' || e.target.name === 'consumo') && !tocado)) {
        f.elements.kwp.value = Math.max(1.5, Math.min(10, Math.round(consumo / p.a * 2) / 2));
      }
      var r = simular(S, p, consumo, num(f, 'kwp'), num(f, 'compra'), num(f, 'excedente'), num(f, 'coste'));
      out.innerHTML = '<div class="sol-grande"><span>Se pagan en</span><strong>' + unDec(r.anos) + ' años</strong><small>en ' + p.n + '</small></div>' +
        '<div class="res">' +
        '<div><span>Ahorro al año</span><strong>' + eur0(r.ahorro) + '</strong></div>' +
        '<div class="dest"><span>Ganancia en 25 años</span><strong>' + eur0(r.neto) + '</strong></div>' +
        '<div><span>Inversión</span><strong>' + eur0(r.coste) + '</strong></div></div>' +
        '<p class="nota">Producen ' + eur0(r.prod).replace(' €', '') + ' kWh/año · cubren el ' + Math.round(r.auto / consumo * 100) + ' % de tu consumo · usas el ' + Math.round(r.auto / r.prod * 100) + ' % de lo que producen.</p>';
    };
    f.addEventListener('input', calc); f.addEventListener('change', calc); calc();
  });

  document.querySelectorAll('form.calc-balcon').forEach(function (f) {
    var out = f.querySelector('.sol-res');
    var calc = function () {
      var p = S.p[f.elements.prov.value], kwp = num(f, 'w') / 1000 * parseFloat(f.elements.pos.value);
      var r = simular(S, p, num(f, 'consumo'), kwp, num(f, 'compra'), 0, 0);
      var anos = r.ahorro ? num(f, 'precio') / r.ahorro : 99;
      out.innerHTML = '<div class="sol-grande"><span>Se paga en</span><strong>' + (anos > 30 ? 'más de 30' : unDec(anos)) + ' años</strong><small>en ' + p.n + '</small></div>' +
        '<div class="res"><div><span>Ahorro al año</span><strong>' + eur0(r.ahorro) + '</strong></div>' +
        '<div class="dest"><span>Produce al año</span><strong>' + Math.round(r.prod) + ' kWh</strong></div>' +
        '<div><span>Aprovechas</span><strong>' + Math.round(r.auto / r.prod * 100) + ' %</strong></div></div>';
    };
    f.addEventListener('input', calc); f.addEventListener('change', calc); calc();
  });

  // ---- Mapa vivo: un punto por municipio, color = sol (kWh/kWp al año)
  var RAMPA = [[13, 8, 135], [126, 3, 168], [204, 71, 120], [248, 149, 64], [240, 249, 33]];
  var colorSol = function (k) {
    var t = Math.max(0, Math.min(1, (k - 1150) / 650)) * (RAMPA.length - 1), i = Math.min(RAMPA.length - 2, Math.floor(t)), f = t - i;
    var a = RAMPA[i], b = RAMPA[i + 1];
    return 'rgb(' + Math.round(a[0] + (b[0] - a[0]) * f) + ',' + Math.round(a[1] + (b[1] - a[1]) * f) + ',' + Math.round(a[2] + (b[2] - a[2]) * f) + ')';
  };
  var norm = function (s) { return s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase(); };
  var cacheMapa = {};
  var cargarMapa = function (src) {
    if (!cacheMapa[src]) cacheMapa[src] = fetch(src).then(function (r) { return r.json(); });
    return cacheMapa[src];
  };

  var FRIO = [[253, 224, 139], [171, 217, 233], [116, 173, 209], [69, 117, 180], [49, 54, 149]];
  var PROVS = {"01":"Álava","02":"Albacete","03":"Alicante","04":"Almería","05":"Ávila","06":"Badajoz","07":"Baleares","08":"Barcelona","09":"Burgos","10":"Cáceres","11":"Cádiz","12":"Castellón","13":"Ciudad Real","14":"Córdoba","15":"A Coruña","16":"Cuenca","17":"Girona","18":"Granada","19":"Guadalajara","20":"Gipuzkoa","21":"Huelva","22":"Huesca","23":"Jaén","24":"León","25":"Lleida","26":"La Rioja","27":"Lugo","28":"Madrid","29":"Málaga","30":"Murcia","31":"Navarra","32":"Ourense","33":"Asturias","34":"Palencia","35":"Las Palmas","36":"Pontevedra","37":"Salamanca","38":"Santa Cruz de Tenerife","39":"Cantabria","40":"Segovia","41":"Sevilla","42":"Soria","43":"Tarragona","44":"Teruel","45":"Toledo","46":"Valencia","47":"Valladolid","48":"Bizkaia","49":"Zamora","50":"Zaragoza","51":"Ceuta","52":"Melilla"};
  var iniciarMapa = function (box) {
    var mini = box.classList.contains('mv-mini');
    var lienzo = box.querySelector('.mv-lienzo'), cv = box.querySelector('canvas'), ctx = cv.getContext('2d');
    var tip = box.querySelector('.mv-tip'), carga = box.querySelector('.mv-carga');
    var col = function (v) {
      var m = D && D.meta;
      if (!m || m.modo !== 'frio') return colorSol(v);
      var t = Math.max(0, Math.min(1, (v - m.min) / (m.max - m.min))) * (FRIO.length - 1), i = Math.min(FRIO.length - 2, Math.floor(t)), f = t - i, x = FRIO[i], y = FRIO[i + 1];
      return 'rgb(' + Math.round(x[0] + (y[0] - x[0]) * f) + ',' + Math.round(x[1] + (y[1] - x[1]) * f) + ',' + Math.round(x[2] + (y[2] - x[2]) * f) + ')';
    };
    var W = 800, H = 760, D = null, provs = [], fijo = null, pulso = 0, intro = 0;
    var vista = { s: 1, x: 0, y: 0 }, base = 1, dpr = 1;

    var medir = function () {
      dpr = window.devicePixelRatio || 1;
      var w = lienzo.clientWidth, h = lienzo.clientHeight;
      cv.width = w * dpr; cv.height = h * dpr; cv.style.width = w + 'px'; cv.style.height = h + 'px';
      base = Math.min(w / W, h / H);
    };
    var aPantalla = function (x, y) {
      var w = lienzo.clientWidth, h = lienzo.clientHeight, k = base * vista.s;
      return [w / 2 + (x - W / 2 - vista.x) * k, h / 2 + (y - H / 2 - vista.y) * k];
    };
    var aMapa = function (px, py) {
      var w = lienzo.clientWidth, h = lienzo.clientHeight, k = base * vista.s;
      return [(px - w / 2) / k + W / 2 + vista.x, (py - h / 2) / k + H / 2 + vista.y];
    };
    var limitar = function () {
      vista.s = Math.max(1, Math.min(24, vista.s));
      var mx = W / 2 * (1 - 1 / vista.s) + 40, my = H / 2 * (1 - 1 / vista.s) + 40;
      vista.x = Math.max(-mx, Math.min(mx, vista.x)); vista.y = Math.max(-my, Math.min(my, vista.y));
    };

    var dibujar = function () {
      if (!D) return;
      var w = lienzo.clientWidth, h = lienzo.clientHeight, k = base * vista.s;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);
      ctx.save();
      ctx.translate(w / 2, h / 2); ctx.scale(k, k); ctx.translate(-W / 2 - vista.x, -H / 2 - vista.y);
      ctx.fillStyle = 'rgba(255,255,255,.035)'; ctx.strokeStyle = 'rgba(255,255,255,.16)'; ctx.lineWidth = 1 / k;
      provs.forEach(function (p) { ctx.fill(p); ctx.stroke(p); });
      ctx.setLineDash([4 / k, 4 / k]); ctx.strokeRect(8, 605, 310, 148); ctx.setLineDash([]);
      var n = D.p.length, lim = intro < 1 ? Math.floor(n * intro) : n;
      var r0 = (mini ? 1.5 : 1.9) / Math.sqrt(vista.s) * (vista.s > 3 ? 1.6 : 1);
      for (var i = 0; i < lim; i++) {
        var q = D.p[i], r = r0 * (1 + Math.min(2.2, Math.log10(Math.max(q[5], 100)) - 2) * 0.45);
        ctx.fillStyle = col(q[4]);
        ctx.globalAlpha = 0.9;
        ctx.beginPath(); ctx.arc(q[2], q[3], r, 0, 6.283); ctx.fill();
      }
      ctx.globalAlpha = 1;
      if (fijo) {
        var rr = (6 + 5 * Math.sin(pulso)) / k + 3 / k;
        ctx.strokeStyle = '#fff'; ctx.lineWidth = 2.5 / k;
        ctx.beginPath(); ctx.arc(fijo[2], fijo[3], rr, 0, 6.283); ctx.stroke();
      }
      ctx.restore();
    };
    var animar = function () {
      if (intro < 1) intro = Math.min(1, intro + 0.035);
      if (fijo) pulso += 0.12;
      dibujar();
      if (intro < 1 || fijo) requestAnimationFrame(animar);
    };

    var anos = function (q) {
      var dsEl = document.getElementById('datos-sol');
      if (!dsEl || !S) return null;
      var pv = S.p[q[1]]; if (!pv) return null;
      var p = { lat: pv.lat, m: pv.m.map(function (v) { return v * q[4] / pv.a; }) };
      var kwp = Math.max(1.5, Math.min(10, Math.round(3500 / q[4] * 2) / 2));
      return simular(S, p, 3500, kwp, 0.18, 0.06, 1300).anos;
    };
    var ficha = function (q, px, py) {
      if (D.meta && D.meta.modo === 'frio') {
        tip.innerHTML = '<b>' + q[0] + '</b><small>' + (PROVS[q[1]] || '') + (q[5] ? ' · ' + q[5].toLocaleString('es-ES') + ' hab.' : '') + '</small>' +
          '<span class="mv-dato"><i style="background:' + col(q[4]) + '"></i>Calefacción: ' + q[4].toLocaleString('es-ES') + ' kWh/año</span>' +
          '<span class="mv-anos">Con aerotermia ahorras <b>' + eur0(q[7]) + '/año</b> frente a gas y <b>' + eur0(q[8]) + '</b> frente a gasóleo</span>' +
          (q[6] && !mini ? '<a href="' + D.base + q[6] + '">Ver ficha completa →</a>' : '');
        tip.hidden = false;
        var w0 = lienzo.clientWidth, tw0 = tip.offsetWidth, th0 = tip.offsetHeight;
        tip.style.left = Math.max(6, Math.min(w0 - tw0 - 6, px - tw0 / 2)) + 'px';
        tip.style.top = (py - th0 - 14 < 4 ? py + 16 : py - th0 - 14) + 'px';
        return;
      }
      var a = anos(q), prov = S && S.p[q[1]] ? S.p[q[1]].n : (PROVS[q[1]] || '');
      tip.innerHTML = '<b>' + q[0] + '</b><small>' + prov + (q[5] ? ' · ' + q[5].toLocaleString('es-ES') + ' hab.' : '') + '</small>' +
        '<span class="mv-dato"><i style="background:' + col(q[4]) + '"></i>' + q[4] + ' kWh/kWp al año</span>' +
        (a ? '<span class="mv-anos">Placas pagadas en <b>' + unDec(a) + ' años</b></span>' : '') +
        (q[6] && !mini ? '<a href="' + D.base + q[6] + '">Ver ficha completa →</a>' : '');
      tip.hidden = false;
      var w = lienzo.clientWidth, tw = tip.offsetWidth, th = tip.offsetHeight;
      tip.style.left = Math.max(6, Math.min(w - tw - 6, px - tw / 2)) + 'px';
      tip.style.top = (py - th - 14 < 4 ? py + 16 : py - th - 14) + 'px';
    };
    var cercano = function (px, py) {
      var m = aMapa(px, py), k = base * vista.s, mejor = null, dm = Math.pow(14 / k, 2);
      for (var i = 0; i < D.p.length; i++) {
        var q = D.p[i], dx = q[2] - m[0], dy = q[3] - m[1], d = dx * dx + dy * dy;
        if (d < dm || (d === dm && mejor && q[5] > mejor[5])) { dm = d; mejor = q; }
      }
      return mejor;
    };
    var irA = function (q, zoom) {
      fijo = q; vista.s = zoom || 7; vista.x = q[2] - W / 2; vista.y = q[3] - H / 2; limitar();
      var p = aPantalla(q[2], q[3]); ficha(q, p[0], p[1]); requestAnimationFrame(animar);
    };

    var arrancar = function () {
      medir();
      cargarMapa(box.dataset.src).then(function (d) {
        D = d; carga.hidden = true;
        provs = Object.keys(d.prov).map(function (c) { return new Path2D(d.prov[c]); });
        var foco = box.dataset.foco;
        animar();
        if (foco) {
          var t = d.p.filter(function (q) { return q[6] === foco; })[0];
          if (t) setTimeout(function () { irA(t, 6); }, 600);
        }
      }).catch(function () { carga.textContent = 'No se pudo cargar el mapa'; });
    };

    if (!mini) {
      var arr = null, toques = {}, dist0 = 0, s0 = 1;
      cv.addEventListener('pointerdown', function (e) {
        toques[e.pointerId] = [e.offsetX, e.offsetY];
        var ids = Object.keys(toques);
        if (ids.length === 2) { var a = toques[ids[0]], b = toques[ids[1]]; dist0 = Math.hypot(a[0] - b[0], a[1] - b[1]); s0 = vista.s; }
        arr = { x: e.offsetX, y: e.offsetY, vx: vista.x, vy: vista.y, movido: false };
        cv.setPointerCapture(e.pointerId);
      });
      cv.addEventListener('pointermove', function (e) {
        if (!D) return;
        if (toques[e.pointerId]) toques[e.pointerId] = [e.offsetX, e.offsetY];
        var ids = Object.keys(toques);
        if (ids.length === 2) {
          var a = toques[ids[0]], b = toques[ids[1]];
          vista.s = s0 * Math.hypot(a[0] - b[0], a[1] - b[1]) / (dist0 || 1); limitar(); dibujar(); return;
        }
        if (arr && ids.length === 1) {
          var k = base * vista.s, dx = e.offsetX - arr.x, dy = e.offsetY - arr.y;
          if (Math.abs(dx) + Math.abs(dy) > 4) arr.movido = true;
          if (arr.movido) { vista.x = arr.vx - dx / k; vista.y = arr.vy - dy / k; limitar(); tip.hidden = true; dibujar(); return; }
        }
        if (e.pointerType === 'mouse' && !fijo) {
          var q = cercano(e.offsetX, e.offsetY);
          if (q) { ficha(q, e.offsetX, e.offsetY); cv.style.cursor = q[6] ? 'pointer' : 'crosshair'; } else { tip.hidden = true; cv.style.cursor = 'grab'; }
        }
      });
      var soltar = function (e) {
        var ids = Object.keys(toques); delete toques[e.pointerId];
        if (arr && !arr.movido && ids.length === 1) {
          var q = cercano(e.offsetX, e.offsetY);
          if (q) {
            if (fijo === q && q[6]) { location.href = D.base + q[6]; return; }
            fijo = q; ficha(q, e.offsetX, e.offsetY); pulso = 0; requestAnimationFrame(animar);
          } else { fijo = null; tip.hidden = true; dibujar(); }
        }
        arr = null;
      };
      cv.addEventListener('pointerup', soltar);
      cv.addEventListener('pointercancel', function (e) { delete toques[e.pointerId]; arr = null; });
      cv.addEventListener('pointerleave', function () { if (!fijo) tip.hidden = true; });
      cv.addEventListener('wheel', function (e) {
        e.preventDefault();
        var m = aMapa(e.offsetX, e.offsetY);
        vista.s *= e.deltaY < 0 ? 1.25 : 0.8; limitar();
        var m2 = aMapa(e.offsetX, e.offsetY);
        vista.x += m[0] - m2[0]; vista.y += m[1] - m2[1]; limitar();
        tip.hidden = !fijo; if (fijo) { var p = aPantalla(fijo[2], fijo[3]); ficha(fijo, p[0], p[1]); }
        dibujar();
      }, { passive: false });
      box.querySelectorAll('.mv-zoom button').forEach(function (b) {
        b.addEventListener('click', function () {
          var z = +b.dataset.z;
          if (z === 0) { vista = { s: 1, x: 0, y: 0 }; fijo = null; tip.hidden = true; }
          else { vista.s *= z > 0 ? 1.6 : 0.625; limitar(); }
          if (fijo) { var p = aPantalla(fijo[2], fijo[3]); ficha(fijo, p[0], p[1]); }
          dibujar();
        });
      });
      var inp = box.querySelector('.mv-buscar input'), sug = box.querySelector('.mv-sug');
      if (inp) {
        inp.addEventListener('input', function () {
          var v = norm(inp.value.trim());
          if (!D || v.length < 2) { sug.hidden = true; return; }
          var res = D.p.filter(function (q) { return norm(q[0]).indexOf(v) !== -1; })
            .sort(function (a, b) { return (norm(b[0]).indexOf(v) === 0) - (norm(a[0]).indexOf(v) === 0) || b[5] - a[5]; }).slice(0, 8);
          sug.innerHTML = res.map(function (q, i) {
            return '<li><button type="button" data-i="' + D.p.indexOf(q) + '"><b>' + q[0] + '</b><small>' + (S && S.p[q[1]] ? S.p[q[1]].n : '') + '</small><i style="background:' + col(q[4]) + '"></i></button></li>';
          }).join('') || '<li class="nada">Sin resultados</li>';
          sug.hidden = false;
        });
        sug.addEventListener('click', function (e) {
          var b = e.target.closest('button'); if (!b) return;
          var q = D.p[+b.dataset.i]; sug.hidden = true; inp.value = q[0]; irA(q, 7);
          lienzo.scrollIntoView({ behavior: 'smooth', block: 'center' });
        });
        inp.addEventListener('keydown', function (e) { if (e.key === 'Enter') { var b = sug.querySelector('button'); if (b) b.click(); } });
      }
    }
    window.addEventListener('resize', function () { medir(); dibujar(); });
    if ('IntersectionObserver' in window) {
      var io = new IntersectionObserver(function (es) { if (es[0].isIntersecting) { io.disconnect(); arrancar(); } }, { rootMargin: '300px' });
      io.observe(box);
    } else arrancar();
  };
  document.querySelectorAll('.mapa-vivo').forEach(iniciarMapa);

  // ---- Calculadora de aerotermia (mismo modelo que generar.py)
  var espN = function (base, mu) {
    var sd = 3.5, z = (base - mu) / sd, erf = function (x) { var t = 1 / (1 + 0.3275911 * Math.abs(x)), y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x); return x >= 0 ? y : -y; };
    return (base - mu) * 0.5 * (1 + erf(z / Math.SQRT2)) + sd * Math.exp(-z * z / 2) / Math.sqrt(2 * Math.PI);
  };
  document.querySelectorAll('form.calc-aero').forEach(function (f) {
    var temps = JSON.parse(f.dataset.temps), precios = JSON.parse(f.dataset.precios), rend = JSON.parse(f.dataset.rend);
    var acsA = +f.dataset.acs, h90 = +f.dataset.h, out = f.querySelector('.aero-res');
    f.elements.sis.addEventListener('change', function () { f.elements.pc.value = precios[f.elements.sis.value]; });
    var calc = function () {
      var h = h90 * num(f, 'm2') / 90 * parseFloat(f.elements.aisl.value), tot = 0, elec = 0;
      temps.forEach(function (t, i) {
        var q = h * DIAS_MES[i] * espN(15, t) * 24, acs = acsA / 12;
        var cop = Math.max(1.8, Math.min(4.6, 3.3 + 0.08 * (t - 7))), copA = Math.max(2, Math.min(3.6, 2.8 + 0.04 * (t - 10)));
        tot += q + acs; elec += q / cop + acs / copA;
      });
      var sis = f.elements.sis.value, actual = tot / rend[sis] * num(f, 'pc'), aero = elec * num(f, 'luz'), ah = actual - aero;
      var anos = ah > 0 ? num(f, 'coste') / ah : 99;
      out.innerHTML = '<div class="sol-grande aero-grande"><span>' + (ah > 0 ? 'Ahorras' : 'Pagarías más:') + '</span><strong>' + eur0(Math.abs(ah)) + ' al año</strong><small>' + (anos < 40 ? 'se paga en ' + unDec(anos) + ' años' : 'no llega a pagarse') + '</small></div>' +
        '<div class="res"><div><span>Gastas ahora</span><strong>' + eur0(actual) + '/año</strong></div>' +
        '<div class="dest"><span>Con aerotermia</span><strong>' + eur0(aero) + '/año</strong></div>' +
        '<div><span>Rendimiento medio</span><strong>' + unDec(tot / elec) + '</strong></div></div>' +
        '<p class="nota">Calor necesario: ' + Math.round(tot).toLocaleString('es-ES') + ' kWh/año · luz que gasta la aerotermia: ' + Math.round(elec).toLocaleString('es-ES') + ' kWh/año.</p>';
    };
    f.addEventListener('input', calc); f.addEventListener('change', calc); calc();
  });

  // ---- Batería: carga en horas baratas, descarga en las caras (mismo modelo que generar.py)
  document.querySelectorAll('form.calc-bat').forEach(function (f) {
    var B = JSON.parse(f.querySelector('#datos-bat').textContent), out = f.querySelector('.bat-res');
    var dia = function (pr, cons, cap, pot) {
      var orden = pr.map(function (p, h) { return h; }).sort(function (a, b) { return pr[b] - pr[a]; });
      var rest = cap * 0.9, gan = 0, uso = 0;
      for (var k = 0; k < 24 && rest > 0; k++) { var h = orden[k], e = Math.min(cons * B.perfil[h], pot, rest); gan += e * pr[h]; uso += e; rest -= e; }
      var baratas = pr.slice().sort(function (a, b) { return a - b; }), falta = uso / 0.9, coste = 0, n = 0;
      while (falta > 1e-9 && n < 24) { var e2 = Math.min(pot, falta); coste += e2 * baratas[n]; falta -= e2; n++; }
      return gan - coste;
    };
    var calc = function () {
      var cons = num(f, 'consumo') / 365, cap = num(f, 'cap'), pot = num(f, 'pot'), s = 0;
      B.precios.forEach(function (p) { s += dia(p, cons, cap, pot); });
      var ah = s / B.precios.length * 365 * B.imp, anos = ah > 0 ? num(f, 'precio') / ah : 99;
      out.innerHTML = '<div class="sol-grande bat-grande"><span>Ahorras</span><strong>' + eur0(ah) + ' al año</strong><small>' + (anos <= 30 ? 'se paga en ' + unDec(anos) + ' años' : 'tarda más de 30 años en pagarse') + '</small></div>' +
        '<p class="nota">Media de los últimos ' + B.precios.length + ' días con el PVPC real (' + B.dias[0] + ' a ' + B.dias[B.dias.length - 1] + ').</p>';
    };
    f.addEventListener('input', calc); calc();
  });
})();
