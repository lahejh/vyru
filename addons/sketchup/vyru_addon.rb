# Vyru add-on loader (SketchUp extension). Install only with your OK: Vyru copies this file and the
# vyru_addon folder into SketchUp's Plugins folder. It listens on 127.0.0.1 only.
require 'sketchup.rb'
require 'extensions.rb'

module Vyru
  module SketchUpAddon
    unless file_loaded?(__FILE__)
      ex = SketchupExtension.new('Vyru', 'vyru_addon/main')
      ex.description = 'Lets Vyru on this PC build and edit designs here (127.0.0.1 only).'
      ex.version = '1.1'
      ex.creator = 'Vyru'
      Sketchup.register_extension(ex, true)
      file_loaded(__FILE__)
    end
  end
end
