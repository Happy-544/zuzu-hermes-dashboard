const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(require('node:path').join(__dirname,'../ui/app.js'),'utf8');
test('stopping voice does not cancel or abort the running task',()=>{
  let voiceStops=0,aborts=0;
  const ctx=vm.createContext({serverBusy:true,running:false,convo:true,liveConnecting:false,voiceWanted:true,
    stopSpeech(){},stopConvo(){voiceStops++},setState(){},refreshStopButton(){},
    activeController:{abort(){aborts++}},fetch(){throw Error('No server cancellation allowed')}});
  vm.runInContext(source.slice(source.indexOf('function stopVoiceOnly(){'),source.indexOf('function cancelTask(){')),ctx);
  ctx.stopVoiceOnly();assert.equal(voiceStops,1);assert.equal(aborts,0);assert.equal(ctx.serverBusy,true);
});
test('closing a voice bridge lets the accepted action finish without replying to dead audio',async()=>{
  const {HermesVoiceBridge}=require('../ui/live-bridge.js');let complete,finished=false;
  const bridge=new HermesVoiceBridge(async()=>{await new Promise(r=>complete=r);finished=true;return {done:true}},()=>{throw Error('Audio is closed')});
  const work=bridge.handle({id:'accepted',name:'hermes_action',args:{request:'Task'}});
  await Promise.resolve();bridge.close();complete();await work;assert.equal(finished,true);
});
