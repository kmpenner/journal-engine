-- Right-to-left and font handling for biblical languages. Explicit spans ([text]{lang=he}) still work,
-- but Hebrew, Aramaic and Syriac script is also detected automatically (see Inlines below).
-- HTML gets dir="rtl"; LaTeX (LuaLaTeX) gets the Hebrew font family and a right-to-left text direction.
local RTL = { he = true, hbo = true, arc = true, syc = true }

local function base(lang) return (lang or ""):match("^[^-]+") end

local function wrap(el, inline)
  local lang = base(el.attributes.lang)
  if FORMAT:match("latex") then
    -- Fonts are set in the preamble; dropping lang keeps Pandoc from loading babel language modules.
    el.attributes.lang = nil
  end
  if not RTL[lang] then return FORMAT:match("latex") and el or nil end
  if FORMAT:match("html") then
    el.attributes.dir = "rtl"
    return el
  end
  if FORMAT:match("latex") then
    if inline then
      return { pandoc.RawInline("latex", "{\\hebrewfont\\textdir TRT "), el, pandoc.RawInline("latex", "}") }
    end
    return { pandoc.RawBlock("latex", "\\begingroup\\hebrewfont\\pardir TRT\\textdir TRT"), el,
             pandoc.RawBlock("latex", "\\par\\endgroup") }
  end
end

function Span(el) return wrap(el, true) end
function Div(el) return wrap(el, false) end

-- Unmarked Hebrew, Aramaic and Syriac: authors need not tag spans. Runs of words in those scripts
-- (with the spaces between them) are detected and wrapped as if marked [text]{lang=he}.
local function is_rtl(s)
  return s:find("[\214\215\220\221]") or s:find("\239[\172\173]")
end

local function rtl_span(inl)
  local s = pandoc.Span(inl, { lang = "he" })
  return wrap(s, true) or s
end

local function split_punct(text)
  local lead, core, trail = text:match("^([%p]*)(.-)([%p]*)$")
  return lead, core, trail
end

function Inlines(inlines)
  local out, run, pend = pandoc.List(), pandoc.List(), nil
  local function flush()
    if #run > 0 then
      local r = rtl_span(run)
      if type(r) == "table" and r.t == nil then out:extend(r) else out:insert(r) end
      run = pandoc.List()
    end
    if pend then out:insert(pend); pend = nil end
  end
  for _, el in ipairs(inlines) do
    if el.t == "Str" and is_rtl(el.text) then
      local lead, core, trail = split_punct(el.text)
      if lead ~= "" then flush(); out:insert(pandoc.Str(lead)) end
      if pend then run:insert(pend); pend = nil end
      run:insert(pandoc.Str(core))
      if trail ~= "" then flush(); out:insert(pandoc.Str(trail)) end
    elseif el.t == "Space" and #run > 0 and not pend then
      pend = el
    else
      flush(); out:insert(el)
    end
  end
  flush()
  return out
end
