const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');

function canvas(){
  const calls={dots:0,clear:0};
  const context={canvas:{width:520,height:520},save(){},restore(){},scale(){},translate(){},
    drawImage(){calls.dots++},rotate(){},clearRect(){calls.clear++},beginPath(){},arc(){calls.dots++},fill(){}};
  return {calls,element:{width:520,height:520,getContext:()=>context,setAttribute(){}}};
}

test('four distinct dot portraits render and expose expressions',()=>{
  const main=canvas(),other=canvas();
  const context=vm.createContext({
    document:{getElementById:id=>id==='avatarCanvas'?main.element:null,
      body:{classList:{contains:()=>false}},hidden:false},
    window:{matchMedia:()=>({matches:false})},performance:{now:()=>1000},
    Image:class {constructor(){this.complete=true;this.naturalWidth=1254;this.naturalHeight=1254;}},
    requestAnimationFrame:()=>1,cancelAnimationFrame(){}
  });
  const code=fs.readFileSync(path.join(__dirname,'../ui/avatar.js'),'utf8');
  vm.runInContext(code,context);
  const avatar=context.window.ZuzuAvatar;
  assert.deepEqual(Object.keys(avatar.profiles),['zuzu','mira','adam','rami']);
  assert.equal(Object.values(avatar.profiles).filter(p=>p.gender==='woman').length,2);
  assert.equal(Object.values(avatar.profiles).filter(p=>p.gender==='man').length,2);
  for(const id of Object.keys(avatar.profiles)){
    avatar.select(id);avatar.thumbnail(other.element,id);
  }
  avatar.setExpression('laugh');avatar.setExpression('frown');avatar.setAudioLevel(.7);
  assert.ok(main.calls.dots>100);
  assert.ok(other.calls.dots>=4);
});
