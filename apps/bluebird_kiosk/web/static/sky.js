// Render once per resize. A static background keeps older players cool.
(() => {
  const sky = document.getElementById('sky');
  function draw() {
    const w = sky.width = innerWidth, h = sky.height = innerHeight;
    const ctx = sky.getContext('2d');
    let seed = 52;
    function random() { seed = seed * 16807 % 2147483647; return seed / 2147483647; }
    const points = Array.from({length:Math.min(210, Math.floor(w*h/7900))}, () => [random()*w, random()*h]);
    for (const [x,y] of points) {
      ctx.beginPath(); ctx.arc(x,y,1+random()*1.8,0,Math.PI*2);
      ctx.fillStyle = '#73d5ff99'; ctx.fill();
      for (const [a,b] of points) {
        if (x >= a || Math.hypot(a-x,b-y)>155) continue;
        ctx.beginPath(); ctx.moveTo(x,y); ctx.lineTo(a,b);
        ctx.strokeStyle = '#69b6ff33'; ctx.stroke();
      }
    }
  }
  window.addEventListener('resize', draw); draw();
})();
