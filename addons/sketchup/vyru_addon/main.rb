# Vyru add-on for SketchUp (2017 and later; uses only what every version since then supports).
#
# Listens on 127.0.0.1 only (default port 8791) for one JSON command per line from Vyru on this PC:
#   hello, build, set_size, list_parts, apply_material, export, undo
# All sizes travel in millimetres. Each part is a group named after it, so you can find it in the Outliner;
# every Vyru change is one undo step in SketchUp too. Nothing goes online.
require 'json'
require 'socket'

module Vyru
  module SketchUpAddon
    PORT = (ENV['VYRU_SKETCHUP_PORT'] || 8791).to_i
    MM = 1.0 / 25.4   # SketchUp works in inches inside

    def self.model
      Sketchup.active_model
    end

    def self.version
      Sketchup.version.to_f
    end

    def self.groups
      model.entities.grep(Sketchup::Group).select { |g| g.get_attribute('vyru', 'part') }
    end

    def self.find(name)
      groups.find { |g| g.name.casecmp(name.to_s).zero? }
    end

    def self.colour(spec)
      c = spec['color'] || [0.8, 0.8, 0.8]
      Sketchup::Color.new((c[0] * 255).round, (c[1] * 255).round, (c[2] * 255).round)
    end

    def self.material_for(name, mats)
      return nil if name.nil? || name.empty?
      m = model.materials[name] || model.materials.add(name)
      spec = mats.find { |x| x['name'] == name }
      if spec
        if spec['albedo'] && File.exist?(spec['albedo'])
          m.texture = spec['albedo']
          size = (spec['size_mm'] || 600).to_f * MM
          m.texture.size = [size, size]
        else
          m.color = colour(spec)
        end
      end
      m
    end

    # a part turned on a lathe: its outline (r, z in mm from the axis) swept round the axis
    def self.turned(entities, part)
      cx, cy = part['axis_mm'].map { |v| v.to_f * MM }
      points = part['profile_local_mm'].map { |r, z| [cx + r.to_f * MM, cy, z.to_f * MM] }
      points = points.each_with_index.reject { |pt, i| i > 0 && pt == points[i - 1] }.map(&:first)
      r = points.map { |pt| pt[0] - cx }.max
      path = entities.add_circle([cx, cy, 0], Z_AXIS, r + 0.01, 48)
      profile = entities.add_face(points)
      profile.followme(path)
      entities.erase_entities(path.select(&:valid?))
    end

    # a round bar bent along a path (mm inside the part's box)
    def self.bar(entities, part)
      pts = part['path_local_mm'].map { |x, y, z| Geom::Point3d.new(x.to_f * MM, y.to_f * MM, z.to_f * MM) }
      pts << pts.first if part['closed']
      path = entities.add_curve(pts)
      normal = pts[0].vector_to(pts[1])
      circle = entities.add_circle(pts[0], normal, part['bar_r_mm'].to_f * MM, 16)
      face = entities.add_face(circle)
      face.followme(path)
      entities.erase_entities(path.select(&:valid?))
    end

    def self.solid(entities, part)
      w, d, h = part['size_mm'].map { |v| v.to_f * MM }
      return turned(entities, part) if part['profile_local_mm']
      return bar(entities, part) if part['path_local_mm']
      case part['shape']
      when 'cylinder'
        circle = entities.add_circle([w / 2, d / 2, 0], Z_AXIS, [w, d].min / 2, 48)
        face = entities.add_face(circle)
        face.reverse! if face.normal.z < 0
        face.pushpull(h)
      when 'cone'
        # a side profile turned around the middle; top_mm is the width at the top (0 = a point)
        r = [w, d].min / 2
        top = [[(part['top_mm'] || 0).to_f * MM / 2, 0].max, r].min
        cx = w / 2
        cy = d / 2
        path = entities.add_circle([cx, cy, 0], Z_AXIS, r + 0.01, 48)
        points = [[cx, cy, 0], [cx + r, cy, 0]]
        points << [cx + top, cy, h] if top > 0.001
        points << [cx, cy, h]
        profile = entities.add_face(points)
        profile.followme(path)
        entities.erase_entities(path.select(&:valid?))
      when 'sphere'
        circle = entities.add_circle([0, 0, 0], Z_AXIS, w / 2, 32)
        path = entities.add_circle([0, 0, 0], X_AXIS, w / 2 + 0.01, 32)
        face = entities.add_face(circle)
        face.followme(path)
        entities.erase_entities(path)
        entities.transform_entities(Geom::Transformation.translation([w / 2, d / 2, h / 2]), entities.to_a)
      else
        face = entities.add_face([0, 0, 0], [w, 0, 0], [w, d, 0], [0, d, 0])
        face.reverse! if face.normal.z < 0
        face.pushpull(h)
      end
    end

    def self.add_part(part, mats)
      g = model.entities.add_group
      g.name = part['name']
      g.set_attribute('vyru', 'part', true)
      g.set_attribute('vyru', 'shape', part['shape'] || 'box')
      g.set_attribute('vyru', 'size_mm', part['size_mm'].to_json)
      solid(g.entities, part)
      x, y, z = (part['position_mm'] || [0, 0, 0]).map { |v| v.to_f * MM }
      t = Geom::Transformation.translation([x, y, z])
      rot = part['rotation_deg'] || [0, 0, 0]
      centre = [x + part['size_mm'][0].to_f * MM / 2, y + part['size_mm'][1].to_f * MM / 2, z + part['size_mm'][2].to_f * MM / 2]
      [[X_AXIS, rot[0]], [Y_AXIS, rot[1]], [Z_AXIS, rot[2]]].each do |axis, deg|
        t = Geom::Transformation.rotation(centre, axis, deg.to_f.degrees) * t if deg.to_f != 0
      end
      g.transform!(t)
      m = material_for(part['material'], mats)
      g.material = m if m
      g
    end

    def self.run(cmd, args)
      case cmd
      when 'hello'
        { 'sketchup' => Sketchup.version, 'addon' => '1.2', 'units' => 'mm' }
      when 'build'
        model.start_operation('Vyru: build', true)
        begin
          groups.each(&:erase!) if args['replace']
          mats = args['materials'] || []
          names = groups.map { |g| g.name.downcase }
          args['parts'].each do |p|
            raise "a part called #{p['name']} already exists" if names.include?(p['name'].downcase)
            add_part(p, mats)
          end
          model.commit_operation
        rescue StandardError
          model.abort_operation
          raise
        end
        { 'parts' => groups.map(&:name) }
      when 'set_size'
        g = find(args['name']) or raise "no part called #{args['name']}"
        model.start_operation('Vyru: set size', true)
        size = JSON.parse(g.get_attribute('vyru', 'size_mm'))
        axis = %w[x y z].index(args['axis'])
        factor = args['mm'].to_f / size[axis]
        bb = g.bounds
        origin = [bb.min.x, bb.min.y, bb.min.z]
        scale = [1, 1, 1]
        scale[axis] = factor
        g.transform!(Geom::Transformation.scaling(origin, *scale))
        size[axis] = args['mm'].to_f
        g.set_attribute('vyru', 'size_mm', size.to_json)
        model.commit_operation
        { 'name' => g.name, 'size_mm' => size }
      when 'list_parts'
        groups.each_with_object({}) do |g, h|
          h[g.name] = { 'size_mm' => JSON.parse(g.get_attribute('vyru', 'size_mm')),
                        'material' => g.material ? g.material.name : nil }
        end
      when 'apply_material'
        g = find(args['name']) or raise "no part called #{args['name']}"
        model.start_operation('Vyru: material', true)
        g.material = material_for(args['material'], args['materials'] || [])
        model.commit_operation
        { 'name' => g.name, 'material' => args['material'] }
      when 'export'
        path = args['path'].to_s
        fmt = (args['format'] || File.extname(path).delete('.')).downcase
        raise "this SketchUp version can't export #{fmt}; use dae or obj" if fmt == 'glb' && version < 23
        ok = model.export(path, false)
        raise 'SketchUp could not export the model' unless ok
        { 'path' => path }
      when 'undo'
        Sketchup.send_action('editUndo:')
        { 'parts' => groups.map(&:name) }
      else
        raise "unknown command #{cmd}"
      end
    end

    def self.serve_once
      return unless @server
      begin
        client = @server.accept_nonblock
      rescue IO::WaitReadable, Errno::EINTR
        return
      end
      line = client.gets
      reply =
        begin
          msg = JSON.parse(line || '{}')
          { 'id' => msg['id'], 'ok' => true, 'result' => run(msg['cmd'], msg['args'] || {}) }
        rescue StandardError => e
          { 'id' => (msg && msg['id']), 'ok' => false, 'error' => e.message }
        end
      client.puts(JSON.generate(reply))
      client.close
    end

    # One line about loading, for Vyru's check (in the Windows temp folder; nothing else is written).
    def self.note(text)
      dir = ENV['TEMP'] || ENV['TMP'] || Dir.pwd
      File.open(File.join(dir, 'vyru_sketchup_addon.log'), 'a') do |f|
        f.puts("#{Time.now.strftime('%Y-%m-%d %H:%M:%S')} SketchUp #{Sketchup.version}: #{text}")
      end
    rescue StandardError
      nil
    end

    def self.start
      return if @server
      begin
        @server = TCPServer.new('127.0.0.1', PORT)
      rescue SystemCallError => e
        @server = nil   # another SketchUp already listens for Vyru; this one stays quiet
        note("not listening (#{e.message})")
        return
      end
      @timer = UI.start_timer(0.2, true) { serve_once }
      note("listening on 127.0.0.1:#{PORT}")
    end

    def self.stop
      UI.stop_timer(@timer) if @timer
      @server.close if @server
      @server = nil
    end
  end
end

unless file_loaded?(__FILE__)
  Vyru::SketchUpAddon.start
  menu = UI.menu('Extensions').add_submenu('Vyru')
  menu.add_item('Stop listening for Vyru') { Vyru::SketchUpAddon.stop }
  menu.add_item('Listen for Vyru again') { Vyru::SketchUpAddon.start }
  file_loaded(__FILE__)
end
