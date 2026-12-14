// Small, dependency-free canvas charts for the two dashboard plots.
// Deliberately implements only the Chart API used by this project.
class Chart {
    constructor(context, config) {
        this.context = context;
        this.canvas = context.canvas;
        this.type = config.type;
        this.data = config.data;
        this.observer = new ResizeObserver(() => this.update());
        this.observer.observe(this.canvas.parentElement);
        this.update();
    }
    update() {
        const canvas = this.canvas;
        const w = Math.max(200, canvas.parentElement.clientWidth);
        const h = Math.max(180, canvas.parentElement.clientHeight || 240);
        const ratio = window.devicePixelRatio || 1;
        canvas.width = w * ratio;
        canvas.height = h * ratio;
        canvas.style.width = w + "px";
        canvas.style.height = h + "px";
        const c = this.context;
        c.setTransform(ratio, 0, 0, ratio, 0, 0);
        c.clearRect(0, 0, w, h);
        const dataset = this.data.datasets[0];
        const values = dataset.data;
        const colors = dataset.backgroundColor;
        const sum = values.reduce((a, b) => a + b, 0);
        canvas.setAttribute("role", "img");
        canvas.setAttribute("aria-label", this.data.labels.map((label, i) => `${label}: ${values[i]}`).join(", "));
        c.font = "12px system-ui";
        c.textAlign = "center";
        if (this.type === "doughnut") {
            const r = Math.min(w / 3, (h - 65) / 2);
            const cy = (h - 35) / 2;
            let angle = -Math.PI / 2;
            c.lineWidth = r * 0.32;
            if (!sum) {
                c.strokeStyle = "#263554";
                c.beginPath(); c.arc(w / 2, cy, r * 0.8, 0, Math.PI * 2); c.stroke();
            }
            values.forEach((value, i) => {
                const next = angle + (sum ? value / sum : 0) * Math.PI * 2;
                c.strokeStyle = colors[i % colors.length];
                c.beginPath(); c.arc(w / 2, cy, r * 0.8, angle, next); c.stroke();
                angle = next;
            });
            c.fillStyle = "#e2e8f0"; c.font = "bold 23px system-ui";
            c.fillText(String(sum), w / 2, cy + 8);
            c.font = "11px system-ui";
            this.data.labels.forEach((label, i) => {
                c.fillStyle = colors[i % colors.length];
                c.fillText(`${label}: ${values[i]}`, (i + 0.5) * w / values.length, h - 15);
            });
        } else {
            const max = Math.max(1, ...values);
            const plotHeight = h - 60;
            values.forEach((value, i) => {
                const x = 24 + (i + 0.2) * (w - 48) / values.length;
                const bw = (w - 48) / values.length * 0.6;
                const bh = value / max * (plotHeight - 20);
                c.fillStyle = colors[i % colors.length];
                c.fillRect(x, plotHeight - bh + 20, bw, bh);
                c.fillStyle = "#cbd5e1";
                c.fillText(`${Number(value).toFixed(1)} ms`, x + bw / 2, plotHeight - bh + 12);
                c.fillText(this.data.labels[i], x + bw / 2, h - 12);
            });
        }
    }
}
