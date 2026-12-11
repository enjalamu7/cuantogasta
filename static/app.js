(function () {
  var fmt = function (x) { return x.toLocaleString('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: x < 1 ? 3 : 2 }) + ' €'; };
  var num = function (f, n) { var el = f.elements[n]; return el ? parseFloat(String(el.value).replace(',', '.')) || 0 : 0; };

  // ---- Hora actual resaltada en el gráfico y la tabla (solo si la página es de hoy)
  var ahora = new Date();
  var partes = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Madrid', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', hour12: false }).formatToParts(ahora);
  var p = {}; partes.forEach(function (x) { p[x.type] = x.value; });
  var hoy = p.year + '-' + p.month + '-' + p.day, hora = parseInt(p.hour, 10) % 24;
  document.querySelectorAll('[data-fecha="' + hoy + '"] [data-hora="' + hora + '"]').forEach(function (el) { el.classList.add('ahora'); });
  var txt = document.querySelector('.ahora-txt[data-fecha="' + hoy + '"]');
  var fila = document.querySelector('table.horas[data-fecha="' + hoy + '"] tr[data-hora="' + hora + '"]');
  if (txt && fila) {
    var c = fila.querySelectorAll('td');
    var nivel = fila.className.indexOf('bajo') >= 0 ? 'barata 🟢' : fila.className.indexOf('alto') >= 0 ? 'cara 🔴' : 'de precio medio 🟠';
    txt.innerHTML = 'Ahora mismo (' + c[0].textContent + ') la luz está <strong>' + nivel + '</strong>: ' + c[1].textContent + ' €/kWh sin impuestos (' + c[2].textContent + ' € con impuestos).';
    txt.hidden = false;
  }

  // ---- Botones de precio
  document.querySelectorAll('.preset button[data-precio]').forEach(function (b) {
    b.addEventListener('click', function () {
      var f = b.closest('form'); f.elements.precio.value = b.dataset.precio; f.dispatchEvent(new Event('input'));
    });
  });

  // ---- Calculadoras de aparato
  document.querySelectorAll('form.calc').forEach(function (f) {
    var out = f.querySelector('.res');
    var calc = function () {
      var precio = num(f, 'precio'), dia, unidad, etiqueta;
      if (f.dataset.modo === 'hora') {
        unidad = num(f, 'w') / 1000 * num(f, 'factor') / 100 * precio; etiqueta = 'Por hora';
        dia = unidad * num(f, 'horas');
      } else if (f.dataset.modo === 'uso') {
        unidad = num(f, 'kwh') * precio; etiqueta = 'Por uso';
        dia = unidad * num(f, 'usos') / 7;
      } else {
        dia = num(f, 'kwh') * precio; unidad = dia; etiqueta = 'Por día';
      }
      out.innerHTML = [[etiqueta, unidad], ['Al día', dia], ['Al mes', dia * 30], ['Al año (todos los días)', dia * 365]]
        .map(function (r) { return '<div><span>' + r[0] + '</span><strong>' + fmt(r[1]) + '</strong></div>'; }).join('');
    };
    var sel = f.elements.preset;
    if (sel) sel.addEventListener('change', function () { if (sel.value) { f.elements.w.value = sel.value; calc(); } });
    f.addEventListener('input', calc); calc();
  });

  // ---- Comparador de calefacción
  document.querySelectorAll('form.calc-cal').forEach(function (f) {
    var out = f.querySelector('.comparativa');
    var calc = function () {
      var precio = num(f, 'precio'), horas = num(f, 'horas');
      var kw = num(f, 'm2') * num(f, 'ais') / 1000; // potencia térmica necesaria
      var termico = kw * 0.6 * horas; // kWh de calor al día
      var filas = [
        ['Bomba de calor (split)', termico / 3],
        ['Radiador de aceite', termico],
        ['Emisor térmico', termico],
        ['Calefactor', termico],
        ['Estufa halógena', kw * horas],
        ['Manta eléctrica (solo tú)', 0.08 * horas]
      ].map(function (r) { return [r[0], r[1] * precio * 30]; });
      var max = Math.max.apply(null, filas.map(function (r) { return r[1]; }));
      var min = Math.min.apply(null, filas.slice(0, 4).map(function (r) { return r[1]; }));
      out.innerHTML = '<p><strong>Coste al mes</strong> calentando ' + num(f, 'm2') + ' m² durante ' + horas + ' h al día:</p>' + filas.map(function (r) {
        return '<div class="fila-cal' + (r[1] === min ? ' mejor' : '') + '"><span>' + r[0] + '</span><div class="barra" style="width:' + Math.max(2, r[1] / max * 100) + '%"></div><strong>' + fmt(r[1]) + '</strong></div>';
      }).join('');
    };
    f.addEventListener('input', calc); calc();
  });
})();
