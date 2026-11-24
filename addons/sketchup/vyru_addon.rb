# Vyru add-on loader (SketchUp extension). Install only with your OK: Vyru copies this file and the
# vyru_addon folder into SketchUp's Plugins folder. It listens on 127.0.0.1 only.
require 'sketchup.rb'
require 'extensions.rb'

module Vyru
  module SketchUpAddon
    unless file_loaded?(__FILE__)
      begin   # one line for Vyru's check: SketchUp found the add-on (main.rb adds a line once it runs)
        dir = ENV['TEMP'] || ENV['TMP'] || Dir.pwd
        File.open(File.join(dir, 'vyru_sketchup_addon.log'), 'a') do |f|
          f.puts("#{Time.now.strftime('%Y-%m-%d %H:%M:%S')} SketchUp #{Sketchup.version}: found in Plugins")
        end
      rescue StandardError
        nil
      end
      ex = SketchupExtension.new('Vyru', 'vyru_addon/main')
      ex.description = 'Lets Vyru on this PC build and edit designs here (127.0.0.1 only).'
      ex.version = '1.4'
      ex.creator = 'Vyru'
      Sketchup.register_extension(ex, true)
      file_loaded(__FILE__)
    end
  end
end
