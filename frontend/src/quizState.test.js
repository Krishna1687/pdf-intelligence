import test from 'node:test';
import assert from 'node:assert/strict';
import {draftKey,recoverDraft,rememberDraft,clearDraft} from './quizState.js';

function storage() {const data=new Map(); return {getItem:key=>data.has(key) ? data.get(key) : null,setItem:(key,value)=>data.set(key,value),removeItem:key=>data.delete(key)};}
test('quiz refresh recovers an unsent answer and preserves intentional clearing',()=>{
  const local=storage();
  assert.equal(recoverDraft(local,'a','1','saved'),'saved');
  rememberDraft(local,'a','1','new wording');
  assert.equal(recoverDraft(local,'a','1','saved'),'new wording');
  rememberDraft(local,'a','1','');
  assert.equal(recoverDraft(local,'a','1','saved'),'');
});
test('quiz acknowledgements never discard newer edits or other session drafts',()=>{
  const local=storage();
  rememberDraft(local,'a','1','newer'); rememberDraft(local,'b','1','other');
  clearDraft(local,'a','1','old','newer');
  assert.equal(local.getItem(draftKey('a','1')),'newer');
  clearDraft(local,'a','1','newer','newer');
  assert.equal(local.getItem(draftKey('a','1')),null);
  assert.equal(recoverDraft(local,'b','1',''),'other');
});
test('quiz acknowledgement preserves a newer draft written by another tab',()=>{
  const local=storage();
  rememberDraft(local,'a','1','submitted');
  // Another tab edits the same question while this tab is saving its old value.
  rememberDraft(local,'a','1','new draft in other tab');
  clearDraft(local,'a','1','submitted','submitted');
  assert.equal(recoverDraft(local,'a','1','submitted'),'new draft in other tab');
});
