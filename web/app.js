/* SPDX-License-Identifier: GPL-3.0-or-later
   Citadel — interface web. Todas as strings vêm de /api/i18n. */
"use strict";

let T = {};
let jogos = [];
let recentes = [];
let filtro = "todos";
let termo = "";
let focoIdx = -1;
let defs = null;
let toastTimer = null;

const $ = id => document.getElementById(id);

/* ---------- i18n ---------- */
function t(chave, vars){
  let s = T[chave] || chave;
  if (vars) for (const k in vars) s = s.split("{" + k + "}").join(String(vars[k]));
  return s;
}
function aplicarI18n(raiz){
  (raiz || document).querySelectorAll("[data-i18n]").forEach(el => { el.textContent = t(el.dataset.i18n); });
  (raiz || document).querySelectorAll("[data-i18n-ph]").forEach(el => { el.placeholder = t(el.dataset.i18nPh); });
  (raiz || document).querySelectorAll("[data-i18n-aria]").forEach(el => { el.setAttribute("aria-label", t(el.dataset.i18nAria)); });
  (raiz || document).querySelectorAll("[data-i18n-title]").forEach(el => { el.title = t(el.dataset.i18nTitle); });
}
async function carregarI18n(){
  const d = await (await fetch("/api/i18n")).json();
  T = d.textos || {};
  document.documentElement.lang = d.idioma || "pt-PT";
  document.title = "Citadel — " + t("subtitulo");
  aplicarI18n();
  return d;
}

/* ---------- API ---------- */
async function api(rota, corpo){
  const op = corpo === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(corpo)
  };
  const r = await fetch(rota, op);
  return r.json();
}

function toast(msg, tipo){
  const el = $("toast");
  el.textContent = msg;
  el.className = "visivel " + (tipo || "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = ""; }, 3600);
}

function avisos(el, lista){
  el.innerHTML = "";
  (lista || []).forEach(a => {
    const d = document.createElement("div"); d.className = "aviso"; d.textContent = a; el.appendChild(d);
  });
  el.hidden = !(lista && lista.length);
}

/* ---------- biblioteca ---------- */
function corresponde(j){
  if (filtro === "favoritos" && !j.favorito) return false;
  if (filtro === "recentes" && !recentes.includes(j.id)) return false;
  if (!["todos","favoritos","recentes"].includes(filtro) && j.platform !== filtro) return false;
  if (termo && !j.title.toLowerCase().includes(termo)) return false;
  return true;
}

function semCapa(j){
  const s = document.createElement("span");
  s.className = "sem-capa"; s.textContent = j.title;
  return s;
}

function desenhar(){
  let visiveis = jogos.filter(corresponde);
  if (filtro === "recentes") visiveis.sort((a, b) => recentes.indexOf(a.id) - recentes.indexOf(b.id));
  const $g = $("grelha");
  $g.innerHTML = "";
  focoIdx = visiveis.length ? Math.min(Math.max(focoIdx, 0), visiveis.length - 1) : -1;
  visiveis.forEach((j, i) => {
    const tile = document.createElement("div"); tile.className = "tile";
    const b = document.createElement("button");
    b.className = "jogar"; b.type = "button";
    b.setAttribute("aria-label", t("jogar_aria", {titulo: j.title, plataforma: j.platform}));
    const capa = document.createElement("div"); capa.className = "capa";
    if (j.cover){
      const img = document.createElement("img");
      img.src = j.cover; img.alt = ""; img.loading = "lazy";
      img.onerror = () => { capa.innerHTML = ""; capa.appendChild(semCapa(j)); };
      capa.appendChild(img);
    } else capa.appendChild(semCapa(j));
    const info = document.createElement("div"); info.className = "info";
    const ti = document.createElement("div"); ti.className = "titulo"; ti.textContent = j.title;
    const p = document.createElement("span"); p.className = "plataforma"; p.textContent = j.platform;
    info.append(ti, p);
    b.append(capa, info);
    b.addEventListener("click", () => lancar(j));
    b.addEventListener("focus", () => { focoIdx = i; marcarFoco(); });
    const f = document.createElement("button");
    f.type = "button"; f.className = "fav" + (j.favorito ? " ativo" : "");
    f.textContent = j.favorito ? "★" : "☆";
    f.setAttribute("aria-label", t(j.favorito ? "fav_remover" : "fav_adicionar"));
    f.title = f.getAttribute("aria-label");
    f.addEventListener("click", ev => { ev.stopPropagation(); alternarFavorito(j); });
    tile.append(b, f);
    $g.appendChild(tile);
  });
  $("contagem").textContent = t("contagem", {n: visiveis.length, total: jogos.length});
  $("vazio").hidden = visiveis.length !== 0 || jogos.length === 0;
  $("boas-vindas").hidden = jogos.length !== 0;
  marcarFoco();
}

function marcarFoco(){
  document.querySelectorAll(".tile").forEach((el, i) => el.classList.toggle("foco", i === focoIdx));
}

function desenharChips(){
  const plats = [...new Set(jogos.map(j => j.platform).filter(Boolean))].sort((a, b) => a.localeCompare(b));
  const nomes = [["todos", t("chip_todos")], ["favoritos", t("chip_favoritos")], ["recentes", t("chip_recentes")]]
    .concat(plats.map(p => [p, p]));
  if (!nomes.some(n => n[0] === filtro)) filtro = "todos";
  const $c = $("chips"); $c.innerHTML = "";
  nomes.forEach(([chave, rotulo]) => {
    const c = document.createElement("button");
    c.className = "chip" + (chave === filtro ? " activo" : "");
    c.type = "button"; c.textContent = rotulo;
    c.addEventListener("click", () => {
      filtro = chave; focoIdx = 0;
      document.querySelectorAll(".chip").forEach(x => x.classList.toggle("activo", x === c));
      desenhar();
    });
    $c.appendChild(c);
  });
  const dl = $("lista-plataformas"); dl.innerHTML = "";
  plats.forEach(p => { const o = document.createElement("option"); o.value = p; dl.appendChild(o); });
}

async function carregar(){
  try{
    const d = await api("/api/games");
    jogos = d.games || [];
    recentes = d.recentes || [];
    avisos($("avisos"), d.avisos);
    desenharChips();
    desenhar();
    desenharManual();
  }catch(e){
    $("contagem").textContent = t("erro_carregar");
    toast(t("erro_carregar"), "erro");
  }
}

async function lancar(j){
  toast(t("a_lancar", {titulo: j.title}));
  try{
    const d = await api("/api/launch", {id: j.id});
    if (d.ok){
      toast(t("lancado", {titulo: j.title}), "ok");
      recentes = [j.id].concat(recentes.filter(x => x !== j.id));
    } else toast(t("erro_prefixo") + " " + (d.error || ""), "erro");
  }catch(e){ toast(t("erro_ligacao"), "erro"); }
}

async function alternarFavorito(j){
  try{
    const d = await api("/api/favorito", {id: j.id, ativo: !j.favorito});
    if (d.ok){ j.favorito = !j.favorito; desenhar(); }
    else toast(t("erro_prefixo") + " " + (d.error || ""), "erro");
  }catch(e){ toast(t("erro_ligacao"), "erro"); }
}

/* ---------- entradas manuais ---------- */
function desenharManual(){
  const ul = $("lista-manual"); ul.innerHTML = "";
  jogos.filter(j => j.manual).forEach(j => {
    const li = document.createElement("li");
    const s = document.createElement("span"); s.textContent = j.title;
    const c = document.createElement("code"); c.textContent = j.platform || "";
    const b = document.createElement("button");
    b.type = "button"; b.className = "botao-icone"; b.textContent = "✕";
    b.setAttribute("aria-label", t("remover")); b.title = t("remover");
    b.addEventListener("click", async () => {
      if (!confirm(t("confirmar_remover", {titulo: j.title}))) return;
      const d = await api("/api/manual/remover", {id: j.id});
      if (d.ok){ toast(t("removido", {titulo: j.title}), "ok"); carregar(); }
      else toast(t("erro_prefixo") + " " + (d.error || ""), "erro");
    });
    li.append(s, c, b); ul.appendChild(li);
  });
}

function atualizarTipoManual(){
  const web = $("m-tipo").value === "web";
  $("m-valor").placeholder = t(web ? "manual_url_ph" : "manual_comando_ph");
  $("m-valor").type = web ? "url" : "text";
}

/* ---------- definições ---------- */
function linhaEmu(e){
  const n = $("t-emu").content.firstElementChild.cloneNode(true);
  aplicarI18n(n);
  n.querySelector(".e-nome").value = e.name || "";
  n.querySelector(".e-plataforma").value = e.platform || "";
  n.querySelector(".e-comando").value = e.command || "";
  n.querySelector(".e-pasta").value = e.rom_dir || "";
  n.querySelector(".e-exts").value = (e.extensions || []).join(" ");
  n.querySelector(".e-remover").addEventListener("click", () => n.remove());
  $("d-emus").appendChild(n);
}

function textoEstado(e){
  if (!e.ativo && e.ativo !== undefined) return t("estado_desativado");
  const linhas = [t("estado_jogos", {n: e.contagem})];
  if (e.detetado.length) e.detetado.forEach(p => linhas.push("✓ " + p));
  else linhas.push(t("estado_nada_detetado"));
  return linhas.join("\n");
}

function preencherDefinicoes(d, idiomas){
  defs = d;
  const v = d.definicoes, e = d.estado, s = d.sistema;
  const sel = $("d-idioma"); sel.innerHTML = "";
  (idiomas || []).forEach(i => {
    const o = document.createElement("option"); o.value = i.codigo; o.textContent = i.nome; sel.appendChild(o);
  });
  sel.value = v.idioma;
  $("d-porta").value = v.porta;
  $("d-pasta-jogos").value = v.pasta_jogos;
  $("d-pasta-jogos").placeholder = e.pasta_jogos.efetiva;
  $("d-pasta-jogos-estado").textContent = t(e.pasta_jogos.existe ? "pasta_existe" : "pasta_nao_existe",
                                            {caminho: e.pasta_jogos.efetiva});
  $("d-browser").value = v.browser;
  $("d-steam-ativo").checked = v.steam.ativo;
  $("d-steam-extra").value = v.steam.pastas_extra.join("\n");
  $("e-steam").textContent = textoEstado(e.steam);
  $("d-heroic-ativo").checked = v.heroic.ativo;
  $("d-heroic-extra").value = v.heroic.pastas_extra.join("\n");
  $("e-heroic").textContent = textoEstado(e.heroic);
  $("d-lutris-ativo").checked = v.lutris.ativo;
  $("d-lutris-bd").value = v.lutris.bd;
  $("e-lutris").textContent = textoEstado(e.lutris);
  $("d-emu-predef").checked = v.emuladores_predefinidos;
  const emus = e.emuladores.detetado;
  $("e-emuladores").textContent = [t("estado_jogos", {n: e.emuladores.contagem})].concat(
    emus.length ? emus.map(x => "✓ " + x.name + " (" + x.platform + ") — " + x.rom_dir +
                        (x.rom_dir_existe ? "" : " " + t("pasta_em_falta")))
                : [t("estado_emu_nenhum")]).join("\n");
  $("d-emus").innerHTML = "";
  v.emuladores.forEach(linhaEmu);
  $("d-catalogo").value = v.catalogo_url;
  const sis = [t("sistema_dados", {caminho: s.dir_dados}),
               t("sistema_porta", {porta: s.porta_ativa}),
               s.imagemagick ? t("sistema_magick_sim", {cmd: s.imagemagick}) : t("sistema_magick_nao"),
               t("sistema_versao", {versao: s.versao, plataforma: s.plataforma})];
  if (s.catalogo_erro) sis.push(t("sistema_catalogo_erro", {detalhe: s.catalogo_erro}));
  $("e-sistema").textContent = sis.join("\n");
  $("e-sistema").classList.add("estado");
  avisos($("def-avisos"), d.avisos);
}

function recolherDefinicoes(){
  const linhas = id => $(id).value.split("\n").map(x => x.trim()).filter(Boolean);
  return {
    idioma: $("d-idioma").value,
    porta: parseInt($("d-porta").value, 10),
    pasta_jogos: $("d-pasta-jogos").value.trim(),
    browser: $("d-browser").value.trim(),
    steam: {ativo: $("d-steam-ativo").checked, pastas_extra: linhas("d-steam-extra")},
    heroic: {ativo: $("d-heroic-ativo").checked, pastas_extra: linhas("d-heroic-extra")},
    lutris: {ativo: $("d-lutris-ativo").checked, bd: $("d-lutris-bd").value.trim()},
    emuladores_predefinidos: $("d-emu-predef").checked,
    emuladores: [...document.querySelectorAll("#d-emus .emu")].map(n => ({
      name: n.querySelector(".e-nome").value.trim(),
      platform: n.querySelector(".e-plataforma").value.trim(),
      command: n.querySelector(".e-comando").value.trim(),
      rom_dir: n.querySelector(".e-pasta").value.trim(),
      extensions: n.querySelector(".e-exts").value.trim().split(/[\s,]+/).filter(Boolean)
    })),
    catalogo_url: $("d-catalogo").value.trim()
  };
}

let idiomasDisponiveis = [];
async function abrirDefinicoes(){
  try{
    preencherDefinicoes(await api("/api/definicoes"), idiomasDisponiveis);
    $("definicoes").showModal();
  }catch(e){ toast(t("erro_ligacao"), "erro"); }
}

async function gravarDefinicoes(){
  const idiomaAntes = defs && defs.definicoes.idioma;
  try{
    const d = await api("/api/definicoes", {definicoes: recolherDefinicoes()});
    if (!d.ok){ toast(t("erro_prefixo") + " " + (d.error || ""), "erro"); return; }
    if (d.definicoes.idioma !== idiomaAntes){
      const i = await carregarI18n(); idiomasDisponiveis = i.idiomas || [];
      desenharStreaming(d.streaming);
    }
    preencherDefinicoes(d, idiomasDisponiveis);
    toast(d.reiniciar ? t("gravado_reiniciar", {porta: d.definicoes.porta}) : t("gravado"), "ok");
    carregar();
  }catch(e){ toast(t("erro_ligacao"), "erro"); }
}

function desenharStreaming(lista){
  const el = $("streaming-lista"); el.innerHTML = "";
  (lista || []).forEach(s => {
    // botão a sério (focável, Enter/Espaço); o servidor só aceita ids do mapa fixo
    const b = document.createElement("button"); b.type = "button"; b.className = "servico";
    b.title = s.nome + " — " + t("streaming_abrir");
    if (s.arte){
      const img = document.createElement("img"); img.src = s.arte; img.alt = ""; img.loading = "lazy";
      b.appendChild(img);
    }
    const nome = document.createElement("span"); nome.textContent = s.nome; b.appendChild(nome);
    const sm = document.createElement("small"); sm.textContent = t("streaming_abrir"); b.appendChild(sm);
    b.addEventListener("click", () => abrirStreaming(s));
    el.appendChild(b);
  });
}

async function abrirStreaming(s){
  toast(t("a_lancar", {titulo: s.nome}));
  try{
    const d = await api("/api/launch", {tipo: "streaming", id: s.id});
    if (d.ok) toast(t("lancado", {titulo: s.nome}), "ok");
    else toast(t("erro_prefixo") + " " + (d.error || ""), "erro");
  }catch(e){ toast(t("erro_ligacao"), "erro"); }
}

/* ---------- teclado / comando ---------- */
document.addEventListener("keydown", e => {
  if ($("definicoes").open) return;
  const tiles = Array.from(document.querySelectorAll(".jogar"));
  if (!tiles.length) return;
  const a = document.activeElement;
  if (a && ["INPUT", "SELECT", "TEXTAREA"].includes(a.tagName)) return;
  const cols = Math.max(1, Math.round($("grelha").offsetWidth / (tiles[0].offsetWidth + 20)));
  let novo = focoIdx;
  if (e.key === "ArrowRight") novo = Math.min(tiles.length - 1, focoIdx + 1);
  else if (e.key === "ArrowLeft") novo = Math.max(0, focoIdx - 1);
  else if (e.key === "ArrowDown") novo = Math.min(tiles.length - 1, focoIdx + cols);
  else if (e.key === "ArrowUp") novo = Math.max(0, focoIdx - cols);
  else if (e.key === "Enter" && focoIdx >= 0 && tiles[focoIdx]){ e.preventDefault(); tiles[focoIdx].click(); return; }
  else if ((e.key === "f" || e.key === "F") && focoIdx >= 0){
    const fav = tiles[focoIdx].parentNode.querySelector(".fav"); if (fav) fav.click(); return;
  }
  else return;
  e.preventDefault();
  focoIdx = novo;
  tiles[focoIdx].focus();
  marcarFoco();
});

/* ---------- arranque ---------- */
document.addEventListener("DOMContentLoaded", async () => {
  try{
    const i = await carregarI18n();
    idiomasDisponiveis = i.idiomas || [];
  }catch(e){ /* sem i18n mostra as chaves; continua */ }
  $("pesquisa").addEventListener("input", e => { termo = e.target.value.trim().toLowerCase(); focoIdx = 0; desenhar(); });
  $("abrir-definicoes").addEventListener("click", abrirDefinicoes);
  $("boas-vindas-definicoes").addEventListener("click", abrirDefinicoes);
  $("d-fechar").addEventListener("click", () => $("definicoes").close());
  $("d-gravar").addEventListener("click", gravarDefinicoes);
  $("d-emu-adicionar").addEventListener("click", () => linhaEmu({}));
  $("m-tipo").addEventListener("change", atualizarTipoManual);
  atualizarTipoManual();
  $("form-manual").addEventListener("submit", async e => {
    e.preventDefault();
    const corpo = {tipo: $("m-tipo").value, title: $("m-titulo").value.trim(),
                   valor: $("m-valor").value.trim(), platform: $("m-plataforma").value.trim()};
    try{
      const d = await api("/api/manual", corpo);
      if (d.ok){ toast(t("manual_adicionado", {titulo: corpo.title}), "ok"); e.target.reset(); atualizarTipoManual(); carregar(); }
      else toast(t("erro_prefixo") + " " + (d.error || ""), "erro");
    }catch(err){ toast(t("erro_ligacao"), "erro"); }
  });
  try{ desenharStreaming((await api("/api/definicoes")).streaming); }catch(e){}
  await carregar();
  if (location.hash === "#definicoes") abrirDefinicoes();
});
