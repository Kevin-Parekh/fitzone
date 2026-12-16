document.addEventListener('DOMContentLoaded', function () {
    var canvas = document.getElementById('fitnessWeightChart');
    var data = document.getElementById('fitnessReportData');
    if (!canvas || !data || !window.Chart) return;
    var report = JSON.parse(data.textContent);
    var points = [{ x: report.starting.date, y: report.starting.weight_kg }];
    report.days.forEach(function (day) {
        if (day.weight !== null) points.push({ x: day.date, y: day.weight });
    });
    if (report.final) points.push({ x: report.final.date, y: report.final.weight_kg });
    points.sort(function (a, b) { return a.x.localeCompare(b.x); });
    var style = getComputedStyle(document.documentElement);
    var muted = style.getPropertyValue('--fz-muted').trim();
    var border = style.getPropertyValue('--fz-border').trim();
    var chart = new Chart(canvas, {
        type: 'line',
        data: {
            labels: points.map(function (point) { return point.x; }),
            datasets: [{ label: 'Recorded weight (kg)', data: points.map(function (point) { return point.y; }),
                borderColor: '#ff683b', backgroundColor: '#ff683b22', pointRadius: 5, tension: 0 }]
        },
        options: {
            maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: {
                x: { ticks: { color: muted }, grid: { color: border } },
                y: { title: { display: true, text: 'Weight (kg)', color: muted },
                    ticks: { color: muted }, grid: { color: border } }
            }
        }
    });
    document.addEventListener('fitzone:themechange', function () {
        var theme = getComputedStyle(document.documentElement);
        var text = theme.getPropertyValue('--fz-muted').trim();
        ['x', 'y'].forEach(function (axis) {
            chart.options.scales[axis].ticks.color = text;
            chart.options.scales[axis].grid.color = theme.getPropertyValue('--fz-border').trim();
        });
        chart.options.scales.y.title.color = text;
        chart.update('none');
    });
});
