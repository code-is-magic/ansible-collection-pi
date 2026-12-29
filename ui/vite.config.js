import {readFileSync} from 'node:fs'
import {displayRenderer} from './display.js'

const display=displayRenderer(process.env.PI_UI_TARGET===undefined?undefined:JSON.parse(process.env.PI_UI_TARGET))
export default {
  define:{PI_TIMEZONE:JSON.stringify(display('@@pi.timezone@@'))},
  build: {
    assetsInlineLimit: 0,
    rollupOptions: {
      output: {
        assetFileNames: 'assets/[name]-[hash][extname]',
      }
    }
  },
  plugins: [{
    name:'display',
    enforce:'pre',
    transformIndexHtml:{order:'pre',handler:display},
    transform(source,id) {
      if(id.endsWith('/main.js')||id.endsWith('/catalog.json')) return display(source)
    }
  }, {
    name:'appearance',
    transformIndexHtml: {order:'post',handler(){
      return [{tag:'script',attrs:{src:'/assets/appearance.js'},injectTo:'head'}]
    }}
  }, {
    name:'font-license',
    generateBundle() {
      this.emitFile({type:'asset', fileName:'assets/font-license.html',
        source:'<!doctype html><meta charset="utf-8"><title>DM Sans</title><pre>' +
          readFileSync('node_modules/@fontsource-variable/dm-sans/LICENSE','utf8').replaceAll('&','&amp;').replaceAll('<','&lt;') + '</pre>'})
    }
  }]
}
