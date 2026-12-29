"""Persistent headless PoB2 LuaJIT worker communicating via newline-delimited JSON RPC."""

from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import sys
import time

LUA_GLOBALSINDEX = -10002

_LUA_BOOTSTRAP = r"""
package.path = "./lua/?.lua;./lua/?/init.lua;./?.lua;" .. package.path
package.cpath = "./?.dll;" .. package.cpath
arg = {}

local callbackTable, mainObject = {}, nil
function runCallback(name, ...)
    if callbackTable[name] then return callbackTable[name](...)
    elseif mainObject and mainObject[name] then return mainObject[name](mainObject, ...) end
end
function SetCallback(name, func) callbackTable[name] = func end
function GetCallback(name) return callbackTable[name] end
function SetMainObject(obj) mainObject = obj end

local ih = {}
ih.__index = ih
function NewImageHandle() return setmetatable({}, ih) end
function ih:Load() self.valid = true end
function ih:Unload() self.valid = false end
function ih:IsValid() return self.valid end
function ih:SetLoadingPriority() end
function ih:ImageSize() return 1, 1 end

function RenderInit() end
function GetScreenSize() return 1920, 1080 end
function GetScreenScale() return 1.0 end
function GetDPIScaleOverridePercent() return 0 end
function SetClearColor() end
function SetDrawLayer() end
function SetViewport() end
function SetDrawColor() end
function DrawImage() end
function DrawImageQuad() end
function DrawString() end
function DrawStringWidth() return 1 end
function DrawStringCursorIndex() return 0 end
function StripEscapes(text)
    return tostring(text or ""):gsub("%^%d", ""):gsub("%^x%x%x%x%x%x%x", "")
end
function GetAsyncCount() return 0 end
function NewFileSearch() return nil end
function IsKeyDown() return false end
function Copy() end
function Paste() return "" end
function Deflate() return "" end
function Inflate() return "" end
function GetTime() return math.floor(os.clock() * 1000) end
function GetScriptPath() return __POB_DIR__ end
function GetRuntimePath() return __POB_DIR__ end
function GetUserPath() return __POB_DIR__ end
function MakeDir() end
function RemoveDir() end
function SetWorkDir() end
function GetWorkDir() return __POB_DIR__ end
function LaunchSubScript() end
function AbortSubScript() end
function IsSubScriptRunning() return false end
function LoadModule(fileName, ...)
    if not fileName:match("%.lua") then fileName = fileName .. ".lua" end
    local func, err = loadfile(fileName)
    if func then return func(...) else error("LoadModule '" .. fileName .. "': " .. tostring(err)) end
end
function PLoadModule(fileName, ...)
    if not fileName:match("%.lua") then fileName = fileName .. ".lua" end
    local func, err = loadfile(fileName)
    if func then return PCall(func, ...) else error("PLoadModule '" .. fileName .. "': " .. tostring(err)) end
end
function PCall(func, ...)
    local ret = { pcall(func, ...) }
    if ret[1] then
        table.remove(ret, 1)
        return nil, unpack(ret)
    else
        return ret[2]
    end
end
function ConPrintf() end
function ConPrintTable() end
function ConExecute() end
function ConClear() end
function SpawnProcess() end
function OpenURL() end
function SetProfiling() end
function Restart() end
function Exit() end
function TakeScreenshot() end
function SetWindowTitle() end
function GetCursorPos() return 0, 0 end
function SetCursorPos() end
function ShowCursor() end
function SetCursorTooltip() end
function GetCloudProvider() return nil end

dofile("Launch.lua")
launch.devMode = true
runCallback("OnInit")
runCallback("OnFrame")

local dkjson = require("dkjson")

local function safeNum(v)
    local n = tonumber(v)
    if not n or n ~= n or n == math.huge or n == -math.huge then
        return 0
    end
    return n
end

local function dpsOf(o)
    if not o then return 0 end
    -- Prefer live-recomputed single-skill fields (CombinedDPS/TotalDPS) before FullDPS,
    -- because GetMiscCalculator fast overrides do not always recompute FullDPS when includeInFullDPS="true".
    local cd = safeNum(o.CombinedDPS)
    if cd > 0 then return cd end
    local td = safeNum(o.TotalDPS)
    if td > 0 then return td end
    local fd = safeNum(o.FullDPS)
    if fd > 0 then return fd end
    local tdot = safeNum(o.TotalDotDPS)
    if tdot > 0 then return tdot end
    local idps = safeNum(o.IgniteDPS)
    if idps > 0 then return idps end
    local dot = safeNum(o.TotalDot)
    if dot > 0 then return dot end
    if type(o.Minion) == "table" then
        local mcd = safeNum(o.Minion.CombinedDPS)
        if mcd > 0 then return mcd end
        local mtd = safeNum(o.Minion.TotalDPS)
        if mtd > 0 then return mtd end
        local mdot = safeNum(o.Minion.TotalDotDPS)
        if mdot > 0 then return mdot end
    end
    return safeNum(o.AverageDamage)
end

local function ehpOf(o)
    if not o then return 0 end
    return safeNum(o.TotalEHP)
end

local function pctOf(newV, baseV)
    if baseV <= 0 then return 0 end
    local p = (newV - baseV) / baseV * 100
    if p ~= p or p == math.huge or p == -math.huge then return 0 end
    return math.floor(p * 100 + 0.5) / 100
end

local function round1(v)
    return math.floor(safeNum(v) * 10 + 0.5) / 10
end

local function trim(s)
    return (tostring(s or ""):gsub("^%s+", ""):gsub("%s+$", ""))
end

local function buildUniqueRaw(cand)
    local lines = {
        "Rarity: UNIQUE",
        tostring(cand.name or "Unknown Unique"),
        tostring(cand.base_type or ""),
        "Quality: 20",
    }
    local imps = cand.implicits or {}
    table.insert(lines, "Implicits: " .. tostring(#imps))
    for _, ln in ipairs(imps) do
        table.insert(lines, tostring(ln))
    end
    for _, ln in ipairs(cand.explicits or {}) do
        table.insert(lines, tostring(ln))
    end
    return table.concat(lines, "\n")
end

local function buildRuneModifiedRaw(origRaw, replacesName, newRuneName, newStats, oldStats)
    local srcLines = {}
    for line in (tostring(origRaw or "") .. "\n"):gmatch("([^\r\n]*)\r?\n") do
        table.insert(srcLines, line)
    end
    -- Remove trailing empty element introduced by appended newline if empty
    while #srcLines > 0 and srcLines[#srcLines] == "" do
        table.remove(srcLines)
    end

    local oldSet = {}
    if oldStats then
        for _, st in ipairs(oldStats) do
            local key = trim(st):lower()
            if key ~= "" then oldSet[key] = true end
        end
    end

    local outLines = {}
    local runeUpdated = false
    local removedCount = 0
    local implicitsIdx = nil
    local oldImpCount = 0

    for _, line in ipairs(srcLines) do
        local stripped = line:gsub("{[^}]*}", "")
        local lowStripped = trim(stripped):lower()

        if line:match("^Rune:%s*") and replacesName and replacesName ~= "" and not runeUpdated then
            local curR = trim(line:gsub("^Rune:%s*", ""))
            if curR:lower() == trim(replacesName):lower() then
                table.insert(outLines, "Rune: " .. tostring(newRuneName))
                runeUpdated = true
            else
                table.insert(outLines, line)
            end
        elseif line:find("{rune}", 1, true) and oldSet[lowStripped] then
            removedCount = removedCount + 1
            oldSet[lowStripped] = nil
        else
            table.insert(outLines, line)
            local impN = line:match("^Implicits:%s*(%d+)")
            if impN and not implicitsIdx then
                implicitsIdx = #outLines
                oldImpCount = tonumber(impN) or 0
            end
        end
    end

    -- Fallback: if oldStats didn't remove any line when replacing, skip leaving stale stat only if matched
    if not runeUpdated then
        local inserted = false
        for i, line in ipairs(outLines) do
            if line:match("^Sockets:%s*") then
                table.insert(outLines, i + 1, "Rune: " .. tostring(newRuneName))
                inserted = true
                break
            end
        end
        if not inserted and implicitsIdx then
            table.insert(outLines, implicitsIdx, "Rune: " .. tostring(newRuneName))
            implicitsIdx = implicitsIdx + 1
        end
    end

    local toInsert = {}
    for _, st in ipairs(newStats or {}) do
        if trim(st) ~= "" then
            table.insert(toInsert, "{enchant}{rune}" .. tostring(st))
        end
    end

    if implicitsIdx then
        local newImpCount = math.max(0, oldImpCount - removedCount + #toInsert)
        outLines[implicitsIdx] = "Implicits: " .. tostring(newImpCount)
        for j = #toInsert, 1, -1 do
            table.insert(outLines, implicitsIdx + 1, toInsert[j])
        end
    else
        for _, ln in ipairs(toInsert) do
            table.insert(outLines, ln)
        end
    end

    return table.concat(outLines, "\n")
end

local function buildBaseline(baseOut)
    return {
        engine = "PoB2 LuaJIT",
        dps = round1(dpsOf(baseOut)),
        ehp = round1(ehpOf(baseOut)),
        es = round1(baseOut.EnergyShield),
        life = round1(baseOut.Life),
        fire_res = round1(baseOut.FireResist),
        cold_res = round1(baseOut.ColdResist),
        lightning_res = round1(baseOut.LightningResist),
        chaos_res = round1(baseOut.ChaosResist),
        str = round1(baseOut.Str),
        dex = round1(baseOut.Dex),
        int = round1(baseOut.Int),
        spirit = round1(baseOut.Spirit),
        max_hit_phys = round1(baseOut.PhysicalMaximumHitTaken),
        max_hit_ele = round1(math.min(
            safeNum(baseOut.FireMaximumHitTaken),
            safeNum(baseOut.ColdMaximumHitTaken),
            safeNum(baseOut.LightningMaximumHitTaken)
        )),
    }
end

local function fullItemDelta(out, baseOut, newItem)
    local baseDps = dpsOf(baseOut)
    local baseEhp = ehpOf(baseOut)
    local d = dpsOf(out)
    local e = ehpOf(out)
    local newFire = safeNum(out.FireResist)
    local newCold = safeNum(out.ColdResist)
    local newLight = safeNum(out.LightningResist)
    local newChaos = safeNum(out.ChaosResist)
    local req = newItem and newItem.requirements or nil
    local reqMet = true
    local reqShort = {}
    if req then
        if safeNum(req.str) > safeNum(out.Str) then
            reqMet = false
            table.insert(reqShort, "Str -" .. tostring(math.ceil(safeNum(req.str) - safeNum(out.Str))))
        end
        if safeNum(req.dex) > safeNum(out.Dex) then
            reqMet = false
            table.insert(reqShort, "Dex -" .. tostring(math.ceil(safeNum(req.dex) - safeNum(out.Dex))))
        end
        if safeNum(req.int) > safeNum(out.Int) then
            reqMet = false
            table.insert(reqShort, "Int -" .. tostring(math.ceil(safeNum(req.int) - safeNum(out.Int))))
        end
    end
    return {
        dps_delta = round1(d - baseDps),
        dps_pct = pctOf(d, baseDps),
        ehp_delta = round1(e - baseEhp),
        ehp_pct = pctOf(e, baseEhp),
        es_delta = round1(safeNum(out.EnergyShield) - safeNum(baseOut.EnergyShield)),
        life_delta = round1(safeNum(out.Life) - safeNum(baseOut.Life)),
        fire_res_delta = round1(newFire - safeNum(baseOut.FireResist)),
        cold_res_delta = round1(newCold - safeNum(baseOut.ColdResist)),
        lightning_res_delta = round1(newLight - safeNum(baseOut.LightningResist)),
        chaos_res_delta = round1(newChaos - safeNum(baseOut.ChaosResist)),
        new_fire_res = round1(newFire),
        new_cold_res = round1(newCold),
        new_lightning_res = round1(newLight),
        new_chaos_res = round1(newChaos),
        req_met = reqMet,
        req_shortfall = reqShort,
    }
end

local function appendExplicitLine(origRaw, modLine)
    local out = tostring(origRaw or "")
    if not out:match("\n$") then out = out .. "\n" end
    return out .. modLine
end

local function removeExplicitLine(origRaw, targetLine)
    local srcLines = {}
    for line in (tostring(origRaw or "") .. "\n"):gmatch("([^\r\n]*)\r?\n") do
        table.insert(srcLines, line)
    end
    while #srcLines > 0 and srcLines[#srcLines] == "" do
        table.remove(srcLines)
    end
    local targetNorm = trim(tostring(targetLine or ""):gsub("{[^}]*}", "")):lower()
    local removed = false
    local outLines = {}
    for _, line in ipairs(srcLines) do
        local stripped = trim(line:gsub("{[^}]*}", "")):lower()
        if not removed and not line:find("{rune}", 1, true) and not line:find("{enchant}", 1, true) and stripped == targetNorm then
            removed = true
        else
            table.insert(outLines, line)
        end
    end
    return table.concat(outLines, "\n"), removed
end

local function handleGearAudit(req, build, calcFunc, baseOut, t0)
    local baseDps = dpsOf(baseOut)
    local baseEhp = ehpOf(baseOut)
    local probes = req.probes or {}
    local slots = req.slots or {
        "Weapon 1", "Weapon 2", "Helmet", "Body Armour", "Gloves",
        "Boots", "Amulet", "Ring 1", "Ring 2", "Belt"
    }

    -- 1. Stat Sensitivity DNA via synthetic probe lines on a neutral ring copy
    local probeSlot = "Ring 1"
    local probeBaseRaw = "Rarity: RARE\nProbe Ring\nRuby Ring\nImplicits: 0\n"
    local pSlotObj = build.itemsTab.slots[probeSlot]
    if pSlotObj and pSlotObj.selItemId and build.itemsTab.items[pSlotObj.selItemId] then
        probeBaseRaw = build.itemsTab.items[pSlotObj.selItemId].raw or probeBaseRaw
    end
    local statWeights = {}
    for _, p in ipairs(probes) do
        local okItem, mItem = pcall(function()
            return new("Item"):Item(appendExplicitLine(probeBaseRaw, p.line))
        end)
        if okItem and mItem then
            local okCalc, out = pcall(calcFunc, { repSlotName = probeSlot, repItem = mItem })
            if okCalc and out then
                statWeights[tostring(p.key)] = {
                    key = tostring(p.key),
                    label = tostring(p.label or p.key),
                    line = tostring(p.line),
                    dps_pct = pctOf(dpsOf(out), baseDps),
                    ehp_pct = pctOf(ehpOf(out), baseEhp),
                    es_delta = round1(safeNum(out.EnergyShield) - safeNum(baseOut.EnergyShield)),
                }
            end
        end
    end

    -- 2. Per-slot mod-by-mod audit (remove each explicit line and measure true loss)
    local slotAudits = {}
    for _, slotName in ipairs(slots) do
        local slotObj = build.itemsTab.slots[slotName]
        local eqItem = slotObj and slotObj.selItemId and build.itemsTab.items[slotObj.selItemId]
        if eqItem and eqItem.raw then
            local mods = {}
            local prefixes = 0
            local suffixes = 0
            local deadCount = 0
            local modLines = eqItem.explicitModLines or {}
            for _, ml in ipairs(modLines) do
                local txt = trim(tostring(ml.line or ""):gsub("{[^}]*}", ""))
                if txt ~= "" and txt ~= "Corrupted" then
                    local okCount = false
                    if ml.affixType == "Prefix" then
                        prefixes = prefixes + 1
                        okCount = true
                    elseif ml.affixType == "Suffix" then
                        suffixes = suffixes + 1
                        okCount = true
                    end
                    local cDps, cEhp, cEs = 0, 0, 0
                    local modRaw, didRemove = removeExplicitLine(eqItem.raw, ml.line)
                    if didRemove then
                        local okM, tmpItem = pcall(function() return new("Item"):Item(modRaw) end)
                        if okM and tmpItem then
                            local okC, out = pcall(calcFunc, { repSlotName = slotName, repItem = tmpItem })
                            if okC and out then
                                -- Contribution = base minus item-without-mod (positive helps build)
                                cDps = -pctOf(dpsOf(out), baseDps)
                                cEhp = -pctOf(ehpOf(out), baseEhp)
                                cEs = round1(safeNum(baseOut.EnergyShield) - safeNum(out.EnergyShield))
                            end
                        end
                    end
                    local isDead = (math.abs(cDps) < 0.05 and math.abs(cEhp) < 0.05)
                    if isDead then deadCount = deadCount + 1 end
                    table.insert(mods, {
                        line = txt,
                        affix_type = tostring(ml.affixType or (okCount and "Mod" or "Explicit")),
                        dps_pct = cDps,
                        ehp_pct = cEhp,
                        es_delta = cEs,
                        is_dead = isDead,
                        crafted = ml.crafted == true,
                    })
                end
            end
            local isRare = tostring(eqItem.rarity or ""):upper() == "RARE"
            local knownTypes = (prefixes + suffixes) > 0
            local totalExplicits = #mods
            local openTotal = isRare and math.max(0, 6 - totalExplicits) or 0
            slotAudits[slotName] = {
                slot = slotName,
                name = tostring(eqItem.name or slotName),
                base_type = tostring(eqItem.baseName or ""),
                rarity = tostring(eqItem.rarity or ""),
                corrupted = eqItem.corrupted == true,
                raw = tostring(eqItem.raw or ""),
                prefixes = prefixes,
                suffixes = suffixes,
                open_prefixes = (isRare and knownTypes) and math.max(0, 3 - prefixes) or 0,
                open_suffixes = (isRare and knownTypes) and math.max(0, 3 - suffixes) or 0,
                open_affixes = openTotal,
                total_explicits = totalExplicits,
                dead_mod_count = deadCount,
                mods = mods,
            }
        end
    end

    local evalMs = math.floor((os.clock() - t0) * 1000 + 0.5)
    local baseline = buildBaseline(baseOut)
    baseline.eval_ms = evalMs
    return dkjson.encode({
        ok = true,
        baseline = baseline,
        stat_weights = statWeights,
        slot_audits = slotAudits,
        eval_ms = evalMs,
    })
end

local function handleEvalItems(req, build, calcFunc, baseOut, t0)
    local results = {}
    for _, entry in ipairs(req.items or {}) do
        local okI, newItem = pcall(function() return new("Item"):Item(entry.raw or "") end)
        if okI and newItem then
            local okC, out = pcall(calcFunc, { repSlotName = entry.slot, repItem = newItem })
            if okC and out then
                results[tostring(entry.key)] = fullItemDelta(out, baseOut, newItem)
            else
                results[tostring(entry.key)] = { error = tostring(out) }
            end
        else
            results[tostring(entry.key)] = { error = tostring(newItem) }
        end
    end
    local evalMs = math.floor((os.clock() - t0) * 1000 + 0.5)
    local baseline = buildBaseline(baseOut)
    baseline.eval_ms = evalMs
    return dkjson.encode({
        ok = true,
        baseline = baseline,
        results = results,
        eval_ms = evalMs,
    })
end

local function handleEvalSupports(req, build, calcFunc, baseOut, t0)
    local baseDps = dpsOf(baseOut)
    local baseEhp = ehpOf(baseOut)
    local baseEs = safeNum(baseOut.EnergyShield)
    local mainGroup = build.skillsTab and build.skillsTab.socketGroupList and build.skillsTab.socketGroupList[1]
    if not mainGroup or not mainGroup.gemList then
        return dkjson.encode({ ok = false, error = "No main socket group found" })
    end
    local gemList = mainGroup.gemList
    local existing = {}
    for _, g in ipairs(gemList) do
        if g.gemId and g.gemId ~= "" then existing[g.gemId] = true end
        if g.skillId and g.skillId ~= "" then existing[g.skillId] = true end
        if g.nameSpec and g.nameSpec ~= "" then existing[string.lower(g.nameSpec)] = true end
    end

    local activeSkill = mainGroup.displaySkillList and mainGroup.displaySkillList[1]
    if not activeSkill and build.calcsTab and build.calcsTab.mainEnv and build.calcsTab.mainEnv.player then
        activeSkill = build.calcsTab.mainEnv.player.mainSkill
    end
    local activeEffect = activeSkill and activeSkill.activeEffect

    -- Build lookup indices over build.data.gems
    local gemsData = (build.data and build.data.gems) or {}
    local bySkillId = {}
    local byName = {}
    for gid, gd in pairs(gemsData) do
        if gd and gd.grantedEffect and gd.grantedEffect.support then
            if gd.grantedEffectId then bySkillId[gd.grantedEffectId] = gd end
            if gd.name then byName[string.lower(gd.name)] = gd end
        end
    end

    local listToTest = {}
    if req.candidates and #req.candidates > 0 then
        for _, cand in ipairs(req.candidates) do
            local gd = (cand.game_id and gemsData[cand.game_id])
                or (cand.granted_effect_id and bySkillId[cand.granted_effect_id])
                or (cand.name and byName[string.lower(cand.name)])
            if gd and gd.grantedEffect and gd.grantedEffect.support then
                table.insert(listToTest, gd)
            end
        end
    else
        for _, gd in pairs(gemsData) do
            if gd and gd.grantedEffect and gd.grantedEffect.support and not gd.grantedEffect.hidden then
                table.insert(listToTest, gd)
            end
        end
    end

    local slotIdx = #gemList + 1
    local results = {}
    for _, gd in ipairs(listToTest) do
        if not existing[gd.id] and not existing[gd.grantedEffectId] and not existing[string.lower(gd.name or "")] then
            local canSupport = true
            if activeEffect and calcLib and calcLib.canGrantedEffectSupportActiveSkill then
                local okCompat, compat = pcall(calcLib.canGrantedEffectSupportActiveSkill, gd.grantedEffect, activeEffect)
                if okCompat and not compat then
                    canSupport = false
                end
            end
            if canSupport then
                gemList[slotIdx] = {
                    level = gd.naturalMaxLevel or 1,
                    quality = 0,
                    count = 1,
                    enabled = true,
                    enableGlobal1 = true,
                    enableGlobal2 = true,
                    gemId = gd.id,
                    nameSpec = gd.name,
                    skillId = gd.grantedEffectId,
                    gemData = gd,
                    statSetIndex = nil,
                    statSetIndexCalcs = nil,
                }
                local ok, out = pcall(calcFunc, nil, false, { fast = true })
                if not ok or not out or (dpsOf(out) == 0 and baseDps > 0) then
                    ok, out = pcall(calcFunc)
                end
                if (not ok or not out or (dpsOf(out) == 0 and baseDps > 0)) and build.skillsTab and build.skillsTab.ProcessSocketGroup then
                    pcall(function()
                        build.skillsTab:ProcessSocketGroup(sg)
                    end)
                    ok, out = pcall(calcFunc)
                    gemList[slotIdx] = nil
                    pcall(function()
                        build.skillsTab:ProcessSocketGroup(sg)
                    end)
                else
                    gemList[slotIdx] = nil
                end
                if ok and out then
                    local newDps = dpsOf(out)
                    table.insert(results, {
                        name = gd.name,
                        game_id = gd.id,
                        granted_effect_id = gd.grantedEffectId,
                        dps_pct = pctOf(newDps, baseDps),
                        dps_delta = round1(newDps - baseDps),
                        dps = round1(newDps),
                        pob_verified = true,
                    })
                end
            end
        end
    end

    table.sort(results, function(a, b)
        if a.dps_pct ~= b.dps_pct then return a.dps_pct > b.dps_pct end
        return tostring(a.name) < tostring(b.name)
    end)

    local evalMs = math.floor((os.clock() - t0) * 1000 + 0.5)
    return dkjson.encode({
        ok = true,
        baseline = {
            engine = "PoB2 LuaJIT",
            dps = round1(baseDps),
            ehp = round1(baseEhp),
            es = round1(baseEs),
            life = round1(baseOut.Life),
            fire_res = round1(baseOut.FireResist),
            cold_res = round1(baseOut.ColdResist),
            lightning_res = round1(baseOut.LightningResist),
            chaos_res = round1(baseOut.ChaosResist),
            str = round1(baseOut.Str),
            dex = round1(baseOut.Dex),
            int = round1(baseOut.Int),
            spirit = round1(baseOut.Spirit),
            eval_ms = evalMs,
        },
        supports = results,
        eval_ms = evalMs,
    })
end

function _poe2_opt_eval(reqJson)
    local t0 = os.clock()
    local req, _, jerr = dkjson.decode(reqJson)
    if not req or jerr then
        return dkjson.encode({ ok = false, error = "JSON decode error: " .. tostring(jerr) })
    end

    local okLoad, errLoad = pcall(function()
        mainObject.main:SetMode("BUILD", false, "OptBuild", req.xml or "")
        runCallback("OnFrame")
        runCallback("OnFrame")
    end)
    if not okLoad then
        return dkjson.encode({ ok = false, error = "Build load failed: " .. tostring(errLoad) })
    end

    local build = mainObject.main.modes["BUILD"]
    if not build or not build.calcsTab then
        return dkjson.encode({ ok = false, error = "BUILD mode failed to initialize" })
    end

    local okCalc, calcFunc, baseOut = pcall(function()
        return build.calcsTab:GetMiscCalculator()
    end)
    if not okCalc or not calcFunc or not baseOut then
        return dkjson.encode({ ok = false, error = "GetMiscCalculator failed: " .. tostring(calcFunc) })
    end

    -- Auto-select the damaging statSet for multi-statSet skills (e.g. Rolling Slam, Tempest Bell)
    if dpsOf(baseOut) == 0 then
        local sg = build.skillsTab and build.skillsTab.socketGroupList and build.skillsTab.socketGroupList[build.mainSocketGroup or 1]
        local ds = sg and sg.displaySkillList and sg.displaySkillList[sg.mainActiveSkill or 1]
        local ae = ds and ds.activeEffect
        local ge = ae and ae.grantedEffect
        local gem = ae and ae.srcInstance
        if ge and gem and ge.statSets and #ge.statSets > 1 and (not gem.statSet or not gem.statSet[ge.id]) then
            local bestIdx = nil
            local bestDps = 0
            for idx = 2, #ge.statSets do
                gem.statSet = gem.statSet or {}
                gem.statSetCalcs = gem.statSetCalcs or {}
                gem.statSet[ge.id] = idx
                gem.statSetCalcs[ge.id] = idx
                pcall(function()
                    build.skillsTab:ProcessSocketGroup(sg)
                    build.buildFlag = true
                    runCallback("OnFrame")
                end)
                local ok2, _, o2 = pcall(function()
                    return build.calcsTab:GetMiscCalculator()
                end)
                if ok2 and o2 and dpsOf(o2) > bestDps then
                    bestDps = dpsOf(o2)
                    bestIdx = idx
                end
            end
            local chosen = bestIdx or 1
            gem.statSet = gem.statSet or {}
            gem.statSetCalcs = gem.statSetCalcs or {}
            gem.statSet[ge.id] = chosen
            gem.statSetCalcs[ge.id] = chosen
            pcall(function()
                build.skillsTab:ProcessSocketGroup(sg)
                build.buildFlag = true
                runCallback("OnFrame")
            end)
            okCalc, calcFunc, baseOut = pcall(function()
                return build.calcsTab:GetMiscCalculator()
            end)
            if not okCalc or not calcFunc or not baseOut then
                return dkjson.encode({ ok = false, error = "GetMiscCalculator failed after statSet probe: " .. tostring(calcFunc) })
            end
        end
    end

    if req.cmd == "gear_audit" then
        return handleGearAudit(req, build, calcFunc, baseOut, t0)
    elseif req.cmd == "eval_items" then
        return handleEvalItems(req, build, calcFunc, baseOut, t0)
    elseif req.cmd == "eval_supports" then
        return handleEvalSupports(req, build, calcFunc, baseOut, t0)
    end

    local baseDps = dpsOf(baseOut)
    local baseEhp = ehpOf(baseOut)
    local baseEs = safeNum(baseOut.EnergyShield)

    local function makeDelta(out)
        if not out then return nil end
        local d = dpsOf(out)
        local e = ehpOf(out)
        local es = safeNum(out.EnergyShield)
        return {
            dps_delta = round1(d - baseDps),
            dps_pct = pctOf(d, baseDps),
            ehp_delta = round1(e - baseEhp),
            ehp_pct = pctOf(e, baseEhp),
            es_delta = round1(es - baseEs),
        }
    end

    local results = {
        passive_additions = {},
        passive_removals = {},
        passive_swaps = {},
        anoints = {},
        components = {},
        uniques = {},
    }

    local cands = req.candidates or {}

    for _, item in ipairs(cands.passive_additions or {}) do
        local addNodes = {}
        local count = 0
        for _, nid in ipairs(item.path_node_ids or { item.node_id }) do
            local nd = build.spec.nodes[tonumber(nid)]
            if nd and not nd.alloc then
                addNodes[nd] = true
                count = count + 1
            end
        end
        if count > 0 then
            local ok, out = pcall(calcFunc, { addNodes = addNodes })
            if ok and out then
                results.passive_additions[tostring(item.key)] = makeDelta(out)
            end
        end
    end

    for _, item in ipairs(cands.passive_removals or {}) do
        local nd = build.spec.nodes[tonumber(item.node_id)]
        if nd and nd.alloc then
            local ok, out = pcall(calcFunc, { removeNodes = { [nd] = true } })
            if ok and out then
                results.passive_removals[tostring(item.key)] = makeDelta(out)
            end
        end
    end

    for _, item in ipairs(cands.passive_swaps or {}) do
        local addNodes = {}
        local remNodes = {}
        local addCount = 0
        for _, nid in ipairs(item.add_path_ids or { item.add_node_id }) do
            local nd = build.spec.nodes[tonumber(nid)]
            if nd and not nd.alloc then
                addNodes[nd] = true
                addCount = addCount + 1
            end
        end
        for _, nid in ipairs(item.drop_node_ids or {}) do
            local nd = build.spec.nodes[tonumber(nid)]
            if nd and nd.alloc then
                remNodes[nd] = true
            end
        end
        if addCount > 0 then
            local ok, out = pcall(calcFunc, { addNodes = addNodes, removeNodes = remNodes })
            if ok and out then
                results.passive_swaps[tostring(item.key)] = makeDelta(out)
            end
        end
    end

    for _, item in ipairs(cands.anoints or {}) do
        local nd = build.spec.nodes[tonumber(item.node_id)]
        if nd then
            local override = { addNodes = { [nd] = true } }
            if item.current_anoint_id and tonumber(item.current_anoint_id) ~= tonumber(item.node_id) then
                local oldNd = build.spec.nodes[tonumber(item.current_anoint_id)]
                if oldNd and oldNd.alloc then
                    override.removeNodes = { [oldNd] = true }
                end
            end
            local ok, out = pcall(calcFunc, override)
            if ok and out then
                results.anoints[tostring(item.key)] = makeDelta(out)
            end
        end
    end

    for _, item in ipairs(cands.components or {}) do
        local slot = build.itemsTab.slots[item.slot]
        local eqItem = slot and slot.selItemId and build.itemsTab.items[slot.selItemId]
        if eqItem and eqItem.raw then
            local okBuild, modItem = pcall(function()
                local rawMod = buildRuneModifiedRaw(
                    eqItem.raw,
                    item.replaces,
                    item.suggested_component,
                    item.stats,
                    item.old_stats
                )
                return new("Item"):Item(rawMod)
            end)
            if okBuild and modItem then
                local ok, out = pcall(calcFunc, { repSlotName = item.slot, repItem = modItem })
                if ok and out then
                    results.components[tostring(item.key)] = makeDelta(out)
                end
            end
        end
    end

    for _, item in ipairs(cands.uniques or {}) do
        local okBuild, uItem = pcall(function()
            return new("Item"):Item(buildUniqueRaw(item))
        end)
        if okBuild and uItem then
            local ok, out = pcall(calcFunc, { repSlotName = item.slot, repItem = uItem })
            if ok and out then
                results.uniques[tostring(item.key)] = makeDelta(out)
            end
        end
    end

    local evalMs = math.floor((os.clock() - t0) * 1000 + 0.5)
    return dkjson.encode({
        ok = true,
        baseline = {
            engine = "PoB2 LuaJIT",
            dps = round1(baseDps),
            ehp = round1(baseEhp),
            es = round1(baseEs),
            life = round1(baseOut.Life),
            fire_res = round1(baseOut.FireResist),
            cold_res = round1(baseOut.ColdResist),
            lightning_res = round1(baseOut.LightningResist),
            chaos_res = round1(baseOut.ChaosResist),
            str = round1(baseOut.Str),
            dex = round1(baseOut.Dex),
            int = round1(baseOut.Int),
            spirit = round1(baseOut.Spirit),
            max_hit_phys = round1(baseOut.PhysicalMaximumHitTaken),
            max_hit_ele = round1(math.min(
                safeNum(baseOut.FireMaximumHitTaken),
                safeNum(baseOut.ColdMaximumHitTaken),
                safeNum(baseOut.LightningMaximumHitTaken)
            )),
            eval_ms = evalMs,
        },
        results = results,
        eval_ms = evalMs,
    })
end

return "READY"
"""


def main() -> int:
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    pob_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    os.add_dll_directory(str(pob_dir))
    os.chdir(str(pob_dir))

    lib = ctypes.CDLL(str(pob_dir / "lua51.dll"))
    lib.luaL_newstate.restype = ctypes.c_void_p
    lib.luaL_openlibs.argtypes = [ctypes.c_void_p]
    lib.luaL_loadstring.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.lua_pcall.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    lib.lua_getfield.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p]
    lib.lua_pushlstring.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
    lib.lua_tolstring.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_size_t)]
    lib.lua_tolstring.restype = ctypes.c_char_p
    lib.lua_settop.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.lua_close.argtypes = [ctypes.c_void_p]

    t0 = time.perf_counter()
    L = lib.luaL_newstate()
    if not L:
        sys.stdout.write(json.dumps({"ready": False, "error": "luaL_newstate failed"}) + "\n")
        sys.stdout.flush()
        return 1

    lib.luaL_openlibs(L)
    pob_posix = str(pob_dir).replace("\\", "/")
    boot_src = _LUA_BOOTSTRAP.replace("__POB_DIR__", json.dumps(pob_posix))
    rc1 = lib.luaL_loadstring(L, boot_src.encode("utf-8"))
    if rc1 != 0:
        err = lib.lua_tolstring(L, -1, None)
        sys.stdout.write(json.dumps({"ready": False, "error": (err or b"load error").decode("utf-8", "replace")}) + "\n")
        sys.stdout.flush()
        return 1

    rc2 = lib.lua_pcall(L, 0, 1, 0)
    if rc2 != 0:
        err = lib.lua_tolstring(L, -1, None)
        sys.stdout.write(json.dumps({"ready": False, "error": (err or b"boot error").decode("utf-8", "replace")}) + "\n")
        sys.stdout.flush()
        return 1

    lib.lua_settop(L, 0)
    boot_ms = round((time.perf_counter() - t0) * 1000)
    sys.stdout.write(json.dumps({"ready": True, "boot_ms": boot_ms}) + "\n")
    sys.stdout.flush()

    try:
        for line in sys.stdin:
            raw = line.strip()
            if not raw:
                continue
            if raw == "__EXIT__":
                break
            req_bytes = raw.encode("utf-8")
            lib.lua_getfield(L, LUA_GLOBALSINDEX, b"_poe2_opt_eval")
            lib.lua_pushlstring(L, req_bytes, len(req_bytes))
            rc = lib.lua_pcall(L, 1, 1, 0)
            if rc != 0:
                err = lib.lua_tolstring(L, -1, None)
                out_str = json.dumps({
                    "ok": False,
                    "error": (err or b"lua error").decode("utf-8", "replace"),
                })
            else:
                res_len = ctypes.c_size_t(0)
                res_ptr = lib.lua_tolstring(L, -1, ctypes.byref(res_len))
                out_str = (res_ptr or b"{}").decode("utf-8", "replace")
            lib.lua_settop(L, 0)
            sys.stdout.write(out_str + "\n")
            sys.stdout.flush()
    finally:
        lib.lua_close(L)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
