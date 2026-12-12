'use strict';
const $ = s => document.querySelector(s);
const tr = document.documentElement.lang === 'tr';
const translate = (en, turkish) => tr ? turkish : en;
const menu = $('#menu'), nav = $('#nav');
function toggle(open) {
  menu.setAttribute('aria-expanded', String(open));
  nav.classList.toggle('open', open);
  menu.textContent = open ? '×' : '☰';
}
menu.onclick = () => toggle(!nav.classList.contains('open'));
nav.onclick = () => toggle(false);
document.addEventListener('keydown', e => { if (e.key === 'Escape') toggle(false); });
function switcher(group, update) {
  const buttons = [...document.querySelectorAll(group + ' button')];
  buttons.forEach((button,index) => button.onclick = () => {
    buttons.forEach(b => b.setAttribute('aria-pressed', String(b === button)));
    update(index);
  });
  buttons[0].click();
}
switcher('#install', i => {
  $('#setup').textContent = 'git clone https://github.com/WeAreTheArtMakers/modAI-local.git\ncd modAI-local\n./setup.sh' +
    (i ? '' : ' --lmstudio') + '\nmodai --list-models';
  $('#note').textContent = !tr ? (i
    ? 'Start Ollama first. Setup pulls the recommended model. To use an existing model, run modai in your project folder.'
    : 'Download google/gemma-4-e2b in LM Studio. Start the local server on port 1234. Run modai --language en in your project folder and open Models and parameters.') : i ? 'Ollama çalışıyor olmalı. Kurulum önerilen modeli indirir. Mevcut bir modeli seçmek için proje dizininde modai yaz.' :
    'LM Studio’dan google/gemma-4-e2b modelini indir. Yerel sunucuyu 1234 portunda başlat. Proje dizininde modai yazıp Model ve parametreler menüsünü aç.';
});
let provider = 0;
const inputs = ['google/gemma-4-e2b','mod-agent:latest','google/gemma-4-e2b'];
const quote = value => "'" + value.replaceAll("'", "'\\''") + "'";
function build() {
  const name = $('#model').value.trim(), task = $('#task').value.trim();
  const hours = $('#hours').value;
  $('#limit').textContent = hours + translate(hours === '1' ? ' hour' : ' hours', ' saat');
  const valid = /^[a-zA-Z0-9][a-zA-Z0-9_.:/-]*$/.test(name) && task && !/[\x00-\x08\x0b-\x1f\x7f]/.test(task);
  const model = provider === 1 || name.startsWith('lmstudio:') ? name : 'lmstudio:' + name;
  $('#command').textContent = valid ? 'modai ' + translate('--language en ', '--language tr ') + '--auto-mode --allow-write --max-hours '+ hours +
    ' --model ' + quote(model) + [' --low-memory --num-ctx 6144','', ' --mode orchestra --internet --allow-cloud --cloud-token-budget 10000'][provider] +
    ' -- ' + quote(task) : translate('Enter a valid model name and task.', 'Geçerli bir model adı ve görev gir.');
  $('[data-copy="command"]').disabled = !valid;
}
switcher('#builder .tabs', i => {
  provider = i;
  $('#model').value = inputs[i];
  $('#modeHint').textContent = !tr ? [
    'A starting point for 16 GiB. One local model, a 6,144-token window and network tools off.',
    'Enter an installed Ollama model. Network and cloud tools are off.',
    'Local coding with optional cloud help. Configure OpenAI, Anthropic, Google or Groq with /cloud setup inside MODAI. Research requests may cost money. Never enter an API key here.'
  ][i] : [
    '16 GiB için başlangıç ayarı. Bir yerel model, 6.144 token bağlam ve kapalı ağ araçları.',
    'Ollama’da yüklü model adını kullan. Ajanın ağ ve bulut araçları kapalıdır.',
    'Yerel kodlayıcı + bulut desteği. Önce MODAI içinde /cloud setup ile OpenAI, Anthropic, Google veya Groq yapılandır. İzinli araştırma istekleri ücretli olabilir. API anahtarını buraya yazma.'
  ][i];
  build();
});
$('#builder').oninput = () => { inputs[provider] = $('#model').value; build(); };
$('#builder').onsubmit = e => e.preventDefault();
let timer;
document.querySelectorAll('[data-copy]').forEach(button => button.onclick = async () => {
  const block = document.getElementById(button.dataset.copy);
  try {
    await navigator.clipboard.writeText(block.textContent);
    $('#status').textContent = translate('Command copied', 'Komut kopyalandı');
  } catch {
    const selection = window.getSelection();
    selection.selectAllChildren(block);
    $('#status').textContent = translate('Text selected. Use Copy.', 'Metin seçildi. Kopyala komutunu kullan.');
  }
  clearTimeout(timer);
  timer = setTimeout(() => $('#status').textContent = '', 2700);
});
$('#replay').onclick = () => {
  const rows = document.querySelectorAll('#log p');
  rows.forEach((row,i) => {
    row.getAnimations().forEach(a => a.cancel());
    row.animate([{opacity:0},{opacity:1}], {duration:200,delay:i*500,fill:'backwards'});
  });
};
const film = $('#film');
const chapters = !tr ? [[0,'Installation'], [11,'Local model'], [22,'Project memory'], [31,'Overnight task'],
  [47,'Fault tracing'], [60,'Monitor and resume'], [71,'Patch review'], [84,'Cloud assistance']] : [[0, "Kurulum"], [8, "Model seçimi"], [16, "Proje belleği"], [25, "Gece modu"], [36, "Hata analizi"], [46, "İzleme ve devam"], [56, "Yama denetimi"], [66, "Bulut desteği"]];
const language = $('.language');
const alternate = language.href;
function updateLanguageLink() {
  const section = ['video','komut','kurulum'].find(id => {
    const box = document.getElementById(id).getBoundingClientRect();
    return box.top < innerHeight / 2 && box.bottom > 90;
  });
  language.href = alternate + (section ? '#' + section : '');
}
addEventListener('scroll', updateLanguageLink, {passive:true});
updateLanguageLink();
const links = chapters.map(([start,title]) => {
  const button = document.createElement('button');
  const num = document.createElement('span');
  num.textContent = new Date(start*1000).toISOString().slice(14,19);
  button.append(num, title);
  button.onclick = () => {
    const seek = () => { film.currentTime = start; };
    if (film.readyState) seek();
    else film.addEventListener('loadedmetadata',seek,{once:true});
    film.play().catch(() => film.focus());
  };
  $('#chapters').append(button);
  return button;
});
function highlight() {
  links.forEach((link,i) => link.setAttribute('aria-current',String(
    film.currentTime >= chapters[i][0] && (i===links.length-1 || film.currentTime<chapters[i+1][0]))));
}
film.ontimeupdate = highlight;
highlight();
function draw() {
  const canvas = $('#wave'), w = canvas.clientWidth, h = canvas.clientHeight;
  const ratio = Math.min(window.devicePixelRatio,2);
  canvas.width=w*ratio; canvas.height=h*ratio;
  const ctx = canvas.getContext('2d');
  ctx.scale(ratio,ratio);
  const stroke = ctx.createLinearGradient(0,0,w,0);
  stroke.addColorStop(0,'#7ebdaf00'); stroke.addColorStop(.36,'#69c9be12');
  stroke.addColorStop(.63,'#acff6c52'); stroke.addColorStop(1,'#7ef5bf38');
  ctx.strokeStyle = stroke; ctx.lineWidth=.85;
  for(let i=0;i<51;i++){
    ctx.beginPath();
    for(let x=0;x<=w+3;x+=3){
      const t=x/w;
      const y=h*(.84+.07*Math.sin(10*t+i*.039)+.04*Math.cos(19*t-i*.021)-.38*Math.pow(t,5))+i*2.4;
      ctx.lineTo(x,y);
    }
    ctx.stroke();
  }
}
window.addEventListener('resize',draw); draw();
