"""Processo que mantém o cálculo do Path of Building carregado (sem janela).

Fala por linhas JSON: lê um pedido por linha no stdin e responde numa linha que começa com "@@" no stdout
(o PoB também escreve mensagens no stdout; o resto é ignorado).

Pedidos:
  {"cmd": "load", "xml_path": "...", "skills": ["Eviscerate", ...]}
  {"cmd": "compare", "raw": "<texto do item como o jogo copia>", "slot": "Weapon 1 Swap"}
      slot é opcional: compara só naquele slot, com o conjunto de armas dele em uso
      "skill": número do grupo de gemas para medir (sem ele, a habilidade principal)
  {"cmd": "jewel_sockets"}: espaços de joia do personagem (árvore e itens) e o que há em cada um
  {"cmd": "compare_sockets", "raw": texto, "slots": [...]}: a joia em cada um desses espaços
  {"cmd": "jewel_batch", "slot": "Jewel 2491", "raws": [...]}: cada joia, uma por vez, nesse espaço
  {"cmd": "jewel_mods", "slot": "Jewel 2491"}: o que cada mod de joia muda nesse espaço
"""
import json
import os
import sys
from pathlib import Path

try:
    from pob_engine.lua_dll import Lua, LuaError
    from paths import RES
    HERE = RES / "pob_engine"
except ImportError:                                   # rodando direto (python worker.py)
    HERE = Path(__file__).resolve().parent
    sys.path.insert(0, str(HERE))
    from lua_dll import Lua, LuaError  # noqa: E402

LUA_SETUP = r'''
function GetVirtualScreenSize() return 1920, 1080 end
__callbackTable__ = { }
function runCallback(name, ...)
  if __callbackTable__[name] then return __callbackTable__[name](...)
  elseif __mainObject__ and __mainObject__[name] then return __mainObject__[name](__mainObject__, ...) end
end
local l_require = require
function require(name) if name == "lcurl.safe" then return end return l_require(name) end
arg = {}
dofile("Launch.lua")
__mainObject__.continuousIntegrationMode = false
runCallback("OnInit")
runCallback("OnFrame")
if __mainObject__.promptMsg then error(__mainObject__.promptMsg) end
build = __mainObject__.main.modes["BUILD"]
adv_json = require "dkjson"

-- Várias habilidades corpo a corpo da 1.0 (Eviscerate, Engage, Cyclone...) vêm no PoB sem as marcas da
-- habilidade. Ele já repõe a de ataque, mas não a de corpo a corpo, e aí ignora o que só vale para ela
-- (o dano da Heavy Swing, "increased Melee Damage"...). Marca as que são de corpo a corpo e vieram vazias.
for _, skill in pairs(data.skills) do
  local t = skill.skillTypes
  if t and not skill.support and t[SkillType.Melee] and t[SkillType.Attack] and not t[SkillType.NonWeaponAttack] then
    local empty = true
    for _, set in ipairs(skill.statSets or {}) do
      if set.baseFlags and next(set.baseFlags) then empty = false end
    end
    if empty then
      for _, set in ipairs(skill.statSets or {}) do set.baseFlags = { attack = true, melee = true } end
    end
  end
end

function adv_stats(o)
  if not o then return {} end
  local dps = o.FullDPS
  if not dps or dps <= 0 then dps = o.CombinedDPS or o.TotalDPS or 0 end
  return { dps = dps, hit = o.AverageHit or o.AverageDamage, speed = o.Speed, crit = o.CritChance,
           life = o.Life, es = o.EnergyShield, mana = o.Mana, spirit = o.Spirit,
           armour = o.Armour, evasion = o.Evasion, ehp = o.TotalEHP,
           fire = o.FireResist, cold = o.ColdResist, lightning = o.LightningResist, chaos = o.ChaosResist,
           movement = (o.EffectiveMovementSpeedMod or 1) * 100, str = o.Str, dex = o.Dex, int = o.Int,
           fire_over = o.FireResistOverCap, cold_over = o.ColdResistOverCap,
           lightning_over = o.LightningResistOverCap, chaos_over = o.ChaosResistOverCap }
end

function adv_skill_name(i)
  local g = build.skillsTab.socketGroupList[i]
  if not g then return "" end
  for _, gem in ipairs(g.gemList or {}) do
    if gem.gemData and gem.gemData.grantedEffect and not gem.gemData.grantedEffect.support then
      return gem.gemData.name or gem.nameSpec or ""
    end
  end
  return g.label or ""
end

-- munição (Incendiary Shot...) ou granada? Diz com qual arma medir cada uma
local function adv_gem_kind(i)
  local g = build.skillsTab.socketGroupList[i]
  for _, gem in ipairs(g and g.gemList or {}) do
    local d = gem.gemData
    if d and d.grantedEffect and not d.grantedEffect.support then
      local t = d.tags or {}
      return t.ammunition and "ammo" or t.grenade and "grenade" or ""
    end
  end
  return ""
end

function adv_pick_skill(hints, forced)
  -- calcula o DPS de cada grupo de gemas; usa o escolhido por você, senão o de maior DPS
  -- entre as skills da build, senão o de maior DPS de todos
  local list = {}
  local bestHint, bestHintDps, bestAny, bestAnyDps = nil, 0, build.mainSocketGroup, -1
  for i, g in ipairs(build.skillsTab.socketGroupList) do
    if g.enabled ~= false then
      build.mainSocketGroup = i
      build.buildFlag = true
      runCallback("OnFrame")
      local d = adv_stats(build.calcsTab.mainOutput).dps or 0
      local name = adv_skill_name(i)
      local match = false
      for _, h in ipairs(hints) do
        if h ~= "" and name:lower():find(h:lower(), 1, true) then match = true end
      end
      list[#list + 1] = { index = i, name = name, dps = d, kind = adv_gem_kind(i), guide = match }
      if match and d > bestHintDps then bestHint, bestHintDps = i, d end
      if d > bestAnyDps then bestAny, bestAnyDps = i, d end
    end
  end
  local pick = bestHint or bestAny
  if forced and forced ~= "" then
    for _, e in ipairs(list) do if e.name == forced then pick = e.index end end
  end
  build.mainSocketGroup = pick
  build.buildFlag = true
  runCallback("OnFrame")
  adv_main_skill = pick
  return pick, list
end

-- Mede com outra habilidade (a que a arma dispara); sem número volta para a principal.
-- Só recalcula quando muda: itens seguidos da mesma posição usam a mesma.
function adv_use_skill(i)
  i = tonumber(i) or adv_main_skill
  if not i or build.mainSocketGroup == i then return end
  build.mainSocketGroup = i
  build.buildFlag = true
  adv_set_base, adv_set_sur = {}, {}
  runCallback("OnFrame")
end

adv_set_base = {}      -- conjunto de armas -> resultado com o seu equipamento de hoje
adv_set_sur = {}       -- o mesmo, cercado de inimigos

-- A importação do PoB às vezes não reconhece nenhuma missão da campanha e tira delas +10% de cada resistência,
-- 100 de Spirit e vida. Se nenhuma está marcada, conta as dos atos que o personagem já passou (pela penalidade).
-- Marcou alguma no PoB (aba Configuration)? Vale o que está lá.
local function adv_quests(penalty)
  local input, act, list = build.configTab.input, 1 - penalty / 10, {}
  for _, q in ipairs(data.questRewards or {}) do
    if q.useConfig and q.Stat then
      local var = "quest" .. q.Description .. q.Area .. q.Info
      if input[var] then return 0 end
      if q.Act < act then list[#list + 1] = var end
    end
  end
  for _, var in ipairs(list) do input[var] = true end
  return #list
end

function adv_load(xml, name, hintsJson, forced, penalty)
  adv_set_base, adv_set_sur = {}, {}
  __mainObject__.main:SetMode("BUILD", false, name, xml)
  runCallback("OnFrame")
  local quests = 0
  if penalty and penalty ~= "" then
    -- penalidade de resistência do ato em que você está (o PoB usa a de Endgame se ninguém mudar)
    build.configTab.input.resistancePenalty = tonumber(penalty)
    quests = adv_quests(tonumber(penalty))
    build.configTab:BuildModList()
    build.buildFlag = true
    runCallback("OnFrame")
  end
  local hints = adv_json.decode(hintsJson) or {}
  local i, list = adv_pick_skill(hints, forced)
  return adv_json.encode({ skill = adv_skill_name(i), skills = list, quests = quests,
                           stats = adv_stats(build.calcsTab.mainOutput) })
end

local function adv_has_sur(item)
  for _, list in ipairs({ "implicitModLines", "explicitModLines", "enchantModLines", "runeModLines" }) do
    for _, ml in ipairs(item and item[list] or {}) do
      if (ml.line or ""):lower():find("while surrounded", 1, true) then return true end
    end
  end
  return false
end

-- Calcula com a opção "Are you surrounded?" da aba Configuration ligada, só durante esta conta
local function adv_surrounded(calcFunc, opts)
  local list = build.configTab.modList
  local n = #list
  list:NewMod("Condition:Surrounded", "FLAG", true, "Config", { type = "Condition", var = "Combat" })
  local ok, out = pcall(calcFunc, opts, true)
  for i = #list, n + 1, -1 do list[i] = nil end
  if not ok then error(out) end
  return adv_stats(out)
end

-- Mod "while Surrounded" (no item novo ou no que sai): comum no mapa, raro em boss. O DPS vira a média dos dois casos,
-- dos dois lados da comparação, e `surround` leva os quatro valores: {hoje, novo} no boss e {hoje, novo} cercado.
local function adv_slot(calcFunc, item, sel, slotName, set, base, key)
  local s = { slot = slotName, replacing = sel and sel.name or "",
              stats = adv_stats(calcFunc({ repSlotName = slotName, repItem = item, weaponSet = set }, true)) }
  if adv_has_sur(item) or adv_has_sur(sel) then
    adv_set_sur[key] = adv_set_sur[key] or adv_surrounded(calcFunc, { weaponSet = set })
    local b2 = adv_set_sur[key]
    local n2 = adv_surrounded(calcFunc, { repSlotName = slotName, repItem = item, weaponSet = set })
    s.surround = { base.dps, s.stats.dps, b2.dps, n2.dps }
    s.base = {}
    for k, v in pairs(base) do s.base[k] = v end
    s.base.dps, s.stats.dps = (base.dps + b2.dps) / 2, (s.stats.dps + n2.dps) / 2
  end
  return s
end

function adv_compare(raw, only)
  local item = new("Item"):Item(raw)
  if not item.base then return adv_json.encode({ error = "o PoB não reconheceu a base do item" }) end
  item:NormaliseQuality()
  local itemsTab = build.itemsTab
  local calcFunc, calcBase = build.calcsTab:GetMiscCalculator()
  local weaponSet = build.calcsTab.mainEnv and build.calcsTab.mainEnv.weaponSet or itemsTab.activeItemSet.weaponSet
  local res = { base = adv_stats(calcBase), slots = {} }
  if only and only ~= "" then
    -- um slot só: calcula com o conjunto de armas dele (I, II ou III) na mão, antes e depois
    local slot = itemsTab.slots[only]
    if not slot then return adv_json.encode({ error = "slot desconhecido: " .. only }) end
    local set = slot.weaponSet
    if set == weaponSet then set = nil end
    if set then
      if not adv_set_base[set] then adv_set_base[set] = adv_stats(calcFunc({ weaponSet = set }, true)) end
      res.base = adv_set_base[set]
    end
    if itemsTab:IsItemValidForSlot(item, only) then
      local sel = itemsTab.items[slot.selItemId]
      res.slots[1] = adv_slot(calcFunc, item, sel, only, set, res.base, set or 0)
    end
    return adv_json.encode(res)
  end
  for slotName, slot in pairs(itemsTab.slots) do
    if itemsTab:IsItemValidForSlot(item, slotName) and not slot.inactive
        and (not slot.weaponSet or slot.weaponSet == weaponSet) and (slot.weaponSet or slot.shown()) then
      local sel = itemsTab.items[slot.selItemId]
      res.slots[#res.slots + 1] = adv_slot(calcFunc, item, sel, slotName, nil, res.base, 0)
    end
  end
  return adv_json.encode(res)
end

-- Calcula com `item` dentro do espaço de joia. Não usa repSlotName: nele o PoB confunde "Weapon 1 Jewel
-- Socket 1" com a própria arma, acha que ela virou de duas mãos e tira a mão secundária da conta.
-- O PoB guarda os mods da joia de raio (Time-Lost) e, trocando de joia, o primeiro nó ainda usa os da anterior
local function adv_forget_radius()
  for _, t in pairs(GlobalCache and GlobalCache.cachedData or {}) do
    if type(t) == "table" then t.radiusJewelData = nil end
  end
end

local function adv_with_jewel(calcFunc, slot, item, set)
  local itemsTab, old = build.itemsTab, slot.selItemId
  itemsTab.items[-77] = item
  slot.selItemId = -77
  adv_forget_radius()
  local ok, out = pcall(calcFunc, { weaponSet = set }, true)
  adv_forget_radius()
  slot.selItemId = old
  itemsTab.items[-77] = nil
  if not ok then error(out) end
  return adv_stats(out)
end

-- A mesma joia em vários espaços; cada espaço leva a sua base (o conjunto de armas pode ser outro)
function adv_compare_sockets(raw, slotsJson)
  local item = new("Item"):Item(raw)
  if not item.base then return adv_json.encode({ error = "o PoB não reconheceu a base do item" }) end
  local itemsTab = build.itemsTab
  local calcFunc, calcBase = build.calcsTab:GetMiscCalculator()
  local weaponSet = build.calcsTab.mainEnv and build.calcsTab.mainEnv.weaponSet or itemsTab.activeItemSet.weaponSet
  local res = { base = adv_stats(calcBase), slots = {} }
  for _, name in ipairs(adv_json.decode(slotsJson)) do
    local slot = itemsTab.slots[name]
    if slot and itemsTab:IsItemValidForSlot(item, name) then
      local set, base = slot.weaponSet, res.base
      if set == weaponSet then set = nil end
      if set then
        if not adv_set_base[set] then adv_set_base[set] = adv_stats(calcFunc({ weaponSet = set }, true)) end
        base = adv_set_base[set]
      end
      local sel = itemsTab.items[slot.selItemId]
      res.slots[#res.slots + 1] = { slot = name, replacing = sel and sel.name or "", base = base,
                                    stats = adv_with_jewel(calcFunc, slot, item, set) }
    end
  end
  return adv_json.encode(res)
end

-- Várias joias, uma de cada vez, no mesmo espaço
function adv_jewel_batch(slotName, rawsJson)
  local itemsTab = build.itemsTab
  local slot = itemsTab.slots[slotName]
  if not slot then return adv_json.encode({ error = "espaço de joia desconhecido: " .. slotName }) end
  local calcFunc, calcBase = build.calcsTab:GetMiscCalculator()
  local set = slot.weaponSet
  local weaponSet = build.calcsTab.mainEnv and build.calcsTab.mainEnv.weaponSet or itemsTab.activeItemSet.weaponSet
  if set == weaponSet then set = nil end
  local res = { base = adv_stats(set and calcFunc({ weaponSet = set }, true) or calcBase), stats = {} }
  for i, raw in ipairs(adv_json.decode(rawsJson)) do
    local item = new("Item"):Item(raw)
    if not item.base then return adv_json.encode({ error = "o PoB não reconheceu a joia" }) end
    if not itemsTab:IsItemValidForSlot(item, slotName) then
      return adv_json.encode({ error = "essa joia não entra em " .. slotName })
    end
    res.stats[i] = adv_with_jewel(calcFunc, slot, item, set)
  end
  return adv_json.encode(res)
end

-- Notável alocado mais perto do espaço, para achar o lugar na árvore
local function adv_near(node)
  local best, name
  for _, n in pairs(build.spec.allocNodes) do
    if n.type == "Notable" and not n.ascendancyName and n.x and node.x then
      local d = (n.x - node.x) ^ 2 + (n.y - node.y) ^ 2
      if not best or d < best then best, name = d, n.dn or n.name end
    end
  end
  return name or ""
end

-- Espaços de joia que o personagem tem: os alocados na árvore e os que ficam dentro dos itens ("Jewel Socket")
function adv_jewel_sockets()
  local itemsTab, list = build.itemsTab, {}
  for _, slot in ipairs(itemsTab.orderedSlots) do
    local ok, parent, node = false, nil, nil
    if slot.nodeId then
      node = build.spec.nodes[slot.nodeId]
      ok = build.spec.allocNodes[slot.nodeId] ~= nil and node and not node.charmSocket
    elseif slot.parentSlot then
      parent = itemsTab.items[slot.parentSlot.selItemId]
      ok = parent and (parent.jewelSocketCount or 0) >= (tonumber(slot.slotName:match("Jewel Socket (%d+)$")) or 99)
    end
    if ok then
      local sel = itemsTab.items[slot.selItemId]
      list[#list + 1] = { slot = slot.slotName, tree = slot.nodeId ~= nil, node = slot.nodeId, set = slot.weaponSet,
                          treeSet = node and node.allocMode or nil, near = node and adv_near(node) or "",
                          parent = parent and parent.name or "", parentSlot = slot.parentSlot and slot.parentSlot.slotName or "",
                          rarity = sel and sel.rarity or "", item = sel and sel.name or "" }
    end
  end
  return adv_json.encode({ sockets = list })
end

-- Quanto cada mod de joia (no valor do meio da faixa) muda no personagem, num espaço vazio de `slotName`
function adv_jewel_mods(slotName)
  local itemsTab = build.itemsTab
  local slot = itemsTab.slots[slotName]
  if not slot then return adv_json.encode({ error = "espaço de joia desconhecido: " .. slotName }) end
  local calcFunc = build.calcsTab:GetMiscCalculator()
  local set = slot.weaponSet
  local weaponSet = build.calcsTab.mainEnv and build.calcsTab.mainEnv.weaponSet or itemsTab.activeItemSet.weaponSet
  if set == weaponSet then set = nil end
  local function run(base, line)
    local item = new("Item"):Item("Rarity: Rare\nTeste\n" .. base .. "\nImplicits: 0\n" .. line)
    return adv_with_jewel(calcFunc, slot, item, set)
  end
  local keys = { strjewel = "Ruby", dexjewel = "Emerald", intjewel = "Sapphire" }
  local res = { base = run("Ruby", ""), mods = {} }
  for id, mod in pairs(data.itemMods.Jewel) do
    local bases = {}
    for i, k in ipairs(mod.weightKey or {}) do
      if keys[k] and (mod.weightVal[i] or 0) > 0 then bases[#bases + 1] = keys[k] end
    end
    if #bases > 0 and mod[1] and not mod[2] then
      local value
      local line = mod[1]:gsub("%((%-?[%d%.]+)%-(%-?[%d%.]+)%)", function(a, b)
        value = value or (tonumber(a) + tonumber(b)) / 2
        return tostring((tonumber(a) + tonumber(b)) / 2)
      end)
      if not value then value = tonumber(line:match("%d+%.?%d*")) end
      local hash
      for h in pairs(mod.tradeHashes or {}) do hash = tostring(h) end
      if value and value ~= 0 and hash then
        res.mods[#res.mods + 1] = { id = id, text = line, value = value, hash = hash, bases = bases,
                                    kind = mod.type, stats = run(bases[1], line) }
      end
    end
  end
  return adv_json.encode(res)
end
'''


def _std_streams():
    """No .exe sem console o Python não liga stdin/stdout; liga direto nos canais que o programa abriu."""
    import msvcrt
    import ctypes
    k = ctypes.windll.kernel32
    if sys.stdout is None:
        fd = msvcrt.open_osfhandle(k.GetStdHandle(-11), os.O_WRONLY)
        sys.stdout = open(fd, "w", encoding="utf-8", buffering=1)
    if sys.stdin is None:
        fd = msvcrt.open_osfhandle(k.GetStdHandle(-10), os.O_RDONLY)
        sys.stdin = open(fd, "r", encoding="utf-8")
    if sys.stderr is None:
        try:
            fd = msvcrt.open_osfhandle(k.GetStdHandle(-12), os.O_WRONLY)
            sys.stderr = open(fd, "w", encoding="utf-8", buffering=1)
        except Exception:
            pass


def main(pob_dir=None):
    _std_streams()
    for st in (sys.stdin, sys.stdout, sys.stderr):        # texto sempre em UTF-8 (erros do PoB têm acento)
        try:
            st.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    pob = Path(pob_dir or sys.argv[1])
    try:
        # as DLLs do PoB (lua-utf8, lcurl…) dependem da lua51.dll que fica na pasta do PoB; no .exe o Windows
        # não procura mais na pasta atual, então a pasta do PoB entra explicitamente na busca de DLLs
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(str(pob))
    except Exception:
        pass
    os.chdir(pob)
    lua = Lua(pob)
    lua.run('package.path = "./?.lua;./lua/?.lua;./lua/?/init.lua;" .. package.path')
    lua.run('dofile([[%s]])' % (HERE / "_SimpleGraphic.def.lua"))

    def reply(obj):
        sys.stdout.write("\n@@" + json.dumps(obj, ensure_ascii=False) + "\n")
        sys.stdout.flush()

    try:
        lua.run(LUA_SETUP, "setup")
        reply({"ok": True, "ready": True})
    except LuaError as e:
        reply({"ok": False, "error": f"o PoB não iniciou: {e}"})
        return

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            if req["cmd"] in ("compare", "compare_sockets", "jewel_mods", "jewel_batch"):
                lua.run(f"adv_use_skill({int(req.get('skill') or 0) or 'nil'})", "skill")
            if req["cmd"] == "load":
                lua.set_string("adv_xml", Path(req["xml_path"]).read_text(encoding="utf-8"))
                lua.set_string("adv_hints", json.dumps(req.get("skills") or []))
                lua.set_string("adv_name", Path(req["xml_path"]).stem)
                lua.set_string("adv_forced", req.get("skill") or "")
                lua.set_string("adv_penalty", "" if req.get("penalty") is None else str(req["penalty"]))
                out = json.loads(lua.run("return adv_load(adv_xml, adv_name, adv_hints, adv_forced, adv_penalty)",
                                         "load"))
                reply({"ok": True, **out})
            elif req["cmd"] == "compare":
                lua.set_string("adv_raw", req["raw"])
                lua.set_string("adv_only", req.get("slot") or "")
                out = json.loads(lua.run("return adv_compare(adv_raw, adv_only)", "compare"))
                reply({"ok": "error" not in out, **out})
            elif req["cmd"] == "jewel_sockets":
                reply({"ok": True, **json.loads(lua.run("return adv_jewel_sockets()", "jewels"))})
            elif req["cmd"] == "compare_sockets":
                lua.set_string("adv_raw", req["raw"])
                lua.set_string("adv_only", json.dumps(req["slots"]))
                out = json.loads(lua.run("return adv_compare_sockets(adv_raw, adv_only)", "comparesockets"))
                reply({"ok": "error" not in out, **out})
            elif req["cmd"] == "jewel_batch":
                lua.set_string("adv_only", req["slot"])
                lua.set_string("adv_raw", json.dumps(req["raws"]))
                out = json.loads(lua.run("return adv_jewel_batch(adv_only, adv_raw)", "jewelbatch"))
                reply({"ok": "error" not in out, **out})
            elif req["cmd"] == "jewel_mods":
                lua.set_string("adv_only", req["slot"])
                out = json.loads(lua.run("return adv_jewel_mods(adv_only)", "jewelmods"))
                reply({"ok": "error" not in out, **out})
            elif req["cmd"] == "quit":
                return
            else:
                reply({"ok": False, "error": "pedido desconhecido"})
        except Exception as e:
            reply({"ok": False, "error": str(e)[:500]})


if __name__ == "__main__":
    main()
