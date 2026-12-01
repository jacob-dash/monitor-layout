-- The viewer's settings menu: the ⋮ button on the control bar opens it, as on a browser's
-- own video player. Playback speed, subtitles and audio, one page each.
-- video_viewer.exe writes this file next to the ModernZ skin and loads it with it.
local mp = require 'mp'

local overlay = mp.create_osd_overlay('ass-events')
overlay.z = 2000 -- above the skin's bar and its shading (the skin draws at 1000)
local SPEEDS = {0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2}
-- In the skin's own units: a 720-high canvas, its bar 60 high at the bottom.
local RES_Y, WIDTH, ROW, PAD, FONT, RIGHT, BOTTOM = 720, 260, 38, 8, 17, 22, 84

local open, page, hover, box, rows = false, 'main', nil, nil, {}

local function speed_name(speed)
    if math.abs(speed - 1) < 0.001 then return 'Normal' end
    return (string.format('%.2f', speed):gsub('0+$', ''):gsub('%.$', '')) .. '×'
end

local function tracks(kind)
    local list = {}
    for _, track in ipairs(mp.get_property_native('track-list') or {}) do
        if track.type == kind then list[#list + 1] = track end
    end
    return list
end

local function track_name(track, number)
    local name = track.title or track.lang or ('Track ' .. number)
    if track.title and track.lang and not track.title:lower():find(track.lang:lower(), 1, true) and #track.lang > 3 then
        name = name .. ' (' .. track.lang .. ')'
    end
    return name
end

local function current_name(kind, property)
    local id = mp.get_property_native(property)
    if not id or id == false or id == 'no' then return 'Off' end
    for number, track in ipairs(tracks(kind)) do
        if track.id == id then return track_name(track, number) end
    end
    return 'Off'
end

local close, render

local function build()
    rows = {}
    if page == 'main' then
        rows[#rows + 1] = {label = 'Playback speed', value = speed_name(mp.get_property_number('speed', 1)), go = 'speed'}
        if #tracks('sub') > 0 then
            rows[#rows + 1] = {label = 'Subtitles', value = current_name('sub', 'sid'), go = 'sub'}
        end
        if #tracks('audio') > 1 then
            rows[#rows + 1] = {label = 'Audio', value = current_name('audio', 'aid'), go = 'audio'}
        end
        return
    end
    local titles = {speed = 'Playback speed', sub = 'Subtitles', audio = 'Audio'}
    rows[1] = {label = titles[page], back = true}
    if page == 'speed' then
        local now = mp.get_property_number('speed', 1)
        for _, speed in ipairs(SPEEDS) do
            rows[#rows + 1] = {label = speed_name(speed), check = math.abs(now - speed) < 0.001,
                run = function() mp.set_property_number('speed', speed) end}
        end
    else
        local property = page == 'sub' and 'sid' or 'aid'
        local now = mp.get_property_native(property)
        if page == 'sub' then
            rows[#rows + 1] = {label = 'Off', check = not now or now == 'no',
                run = function() mp.set_property(property, 'no') end}
        end
        for number, track in ipairs(tracks(page)) do
            rows[#rows + 1] = {label = track_name(track, number), check = now == track.id,
                run = function() mp.set_property_number(property, track.id) end}
        end
    end
end

local function canvas()
    local dims = mp.get_property_native('osd-dimensions') or {}
    local w, h = dims.w or 0, dims.h or 0
    if w <= 0 or h <= 0 then return nil end
    return RES_Y * w / h, RES_Y / h
end

local function rect(x1, y1, x2, y2, radius, color, alpha)
    local r = math.min(radius, (x2 - x1) / 2, (y2 - y1) / 2)
    local path
    if r <= 0 then
        path = string.format('m %d %d l %d %d l %d %d l %d %d', x1, y1, x2, y1, x2, y2, x1, y2)
    else
        local k = r * 0.45
        path = string.format(
            'm %d %d l %d %d b %d %d %d %d %d %d l %d %d b %d %d %d %d %d %d l %d %d b %d %d %d %d %d %d l %d %d b %d %d %d %d %d %d',
            x1 + r, y1, x2 - r, y1, x2 - k, y1, x2, y1 + k, x2, y1 + r,
            x2, y2 - r, x2, y2 - k, x2 - k, y2, x2 - r, y2,
            x1 + r, y2, x1 + k, y2, x1, y2 - k, x1, y2 - r,
            x1, y1 + r, x1, y1 + k, x1 + k, y1, x1 + r, y1)
    end
    return string.format('{\\an7\\pos(0,0)\\bord0\\shad0\\1c&H%s&\\1a&H%s&\\p1}%s{\\p0}', color, alpha, path)
end

local function text(x, y, align, body, color, size, bold)
    body = body:gsub('\\', '\\\\'):gsub('{', '\\{'):gsub('}', '\\}'):gsub('\n', ' ')
    return string.format('{\\an%d\\pos(%d,%d)\\bord0\\shad0\\fs%d\\b%d\\1c&H%s&\\1a&H00&}%s',
        align, x, y, size or FONT, bold and 1 or 0, color or 'FFFFFF', body)
end

local function check_mark(x, y)
    return string.format('{\\an7\\pos(%d,%d)\\bord0\\shad0\\1c&HFFFFFF&\\1a&H00&\\p1}m 0 7 l 2 5 l 5 8 l 12 1 l 14 3 l 5 12{\\p0}', x, y - 6)
end

render = function()
    if not open then overlay:remove() return end
    local res_x = canvas()
    if not res_x then return end
    build()
    local height = PAD * 2 + #rows * ROW
    local x2, y2 = res_x - RIGHT, RES_Y - BOTTOM
    local x1, y1 = x2 - WIDTH, y2 - height
    box = {x1 = x1, y1 = y1, x2 = x2, y2 = y2}
    local options = page ~= 'main'
    local events = {rect(x1, y1, x2, y2, 12, '1C1C1C', '1A')}
    for index, row in ipairs(rows) do
        local top = y1 + PAD + (index - 1) * ROW
        local middle = top + ROW / 2
        row.top, row.bottom = top, top + ROW
        if hover == index then events[#events + 1] = rect(x1, top, x2, top + ROW, 0, 'FFFFFF', 'E6') end
        if row.back then
            events[#events + 1] = text(x1 + 16, middle, 4, '‹', 'FFFFFF', FONT + 6)
            events[#events + 1] = text(x1 + 34, middle, 4, row.label, 'FFFFFF', FONT, true)
            if index < #rows then
                events[#events + 1] = rect(x1, top + ROW - 1, x2, top + ROW, 0, 'FFFFFF', 'CC')
            end
        elseif options then
            if row.check then events[#events + 1] = check_mark(x1 + 16, middle) end
            events[#events + 1] = text(x1 + 44, middle, 4, row.label)
        else
            events[#events + 1] = text(x1 + 16, middle, 4, row.label)
            events[#events + 1] = text(x2 - 30, middle, 6, row.value, 'DDDDDD')
            events[#events + 1] = text(x2 - 14, middle, 6, '›', 'DDDDDD', FONT + 6)
        end
    end
    overlay.res_x, overlay.res_y = math.floor(res_x + 0.5), RES_Y
    overlay.data = table.concat(events, '\n')
    overlay:update()
end

local function row_at()
    if not box then return nil end
    local res_x, ratio = canvas()
    if not res_x then return nil end
    local mouse = mp.get_property_native('mouse-pos') or {}
    local x, y = (mouse.x or -1) * ratio, (mouse.y or -1) * ratio
    if x < box.x1 or x > box.x2 or y < box.y1 or y > box.y2 then return nil, false end
    for index, row in ipairs(rows) do
        if row.top and y >= row.top and y < row.bottom then return index, true end
    end
    return nil, true
end

local function moved()
    local index = row_at()
    if index ~= hover then hover = index; render() end
end

local function click(event)
    if event.event ~= 'down' then return end
    local index, inside = row_at()
    if not inside then close() return end
    local row = index and rows[index]
    if not row then return end
    if row.back then page = 'main'
    elseif row.go then page = row.go
    elseif row.run then row.run(); page = 'main' end
    hover = nil
    render()
end

local watched = {'speed', 'sid', 'aid', 'track-list', 'osd-dimensions'}

local function show()
    open, page, hover = true, 'main', nil
    mp.commandv('script-message-to', 'modernz', 'osc-visibility', 'always', 'no-osd')
    mp.add_forced_key_binding('MBTN_LEFT', 'viewer-menu-click', click, {complex = true})
    mp.add_forced_key_binding('MBTN_LEFT_DBL', 'viewer-menu-double', function() end)
    mp.add_forced_key_binding('ESC', 'viewer-menu-escape', function()
        if page ~= 'main' then page = 'main'; render() else close() end
    end)
    mp.observe_property('mouse-pos', 'native', moved)
    for _, name in ipairs(watched) do mp.observe_property(name, 'native', render) end
    render()
end

close = function()
    if not open then return end
    open, box = false, nil
    mp.unobserve_property(moved)
    mp.unobserve_property(render)
    for _, name in ipairs({'viewer-menu-click', 'viewer-menu-double', 'viewer-menu-escape'}) do
        mp.remove_key_binding(name)
    end
    mp.commandv('script-message-to', 'modernz', 'osc-visibility', 'auto', 'no-osd')
    overlay:remove()
end

mp.register_script_message('toggle', function() if open then close() else show() end end)
mp.register_event('end-file', close)
