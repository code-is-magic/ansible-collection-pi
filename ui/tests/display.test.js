import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {displayRenderer} from '../display.js'

const fixture={hostname:'test-pi',user:'dev',timezone:'America/New_York',workspace:'/home/dev/work'}

test('alternate display renders the heading, time zone and workspace guide without exposing other settings',()=>{
  const render=displayRenderer(fixture)
  const read=name=>render(readFileSync(new URL('../'+name,import.meta.url),'utf8'))
  assert.match(read('index.html'),/>test-pi<\/span>/)
  assert.match(read('index.html'),/New York time/)
  assert.match(read('catalog.json'),/\/home\/dev\/work/)
  assert.doesNotMatch(read('main.js'),/demo-pi|@@pi/)
  assert.throws(()=>render('@@pi.control_hostname@@'))
})

test('dashboard refuses arbitrary inventory, unexpected shell syntax and unknown timezone',()=>{
  for(const invalid of [{user:'test;id'},{hostname:'<tag>'},{timezone:'Not/AZone'},
    {workspace:'/home/dev/../root'},{private:'unknown'}])
    assert.throws(()=>displayRenderer({...fixture,...invalid}))
})
