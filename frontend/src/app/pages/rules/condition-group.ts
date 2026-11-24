import { ChangeDetectionStrategy, Component, input, output } from '@angular/core';
import { ReactiveFormsModule } from '@angular/forms';
import { Dropdown } from '../../shared/dropdown';
import {
  CHANNELS,
  DIRECTIONS,
  DIRECTION_LABEL,
  FIELDS,
  FIELD_LABEL,
  FIELD_NAMES,
  emptyGroup,
  emptyLeaf,
  opLabel,
  takesList,
  takesWords,
} from './condition';
import {
  GroupForm,
  LeafForm,
  MAX_GROUP_DEPTH,
  NodeForm,
  addWord,
  changeField,
  changeOp,
  groupForm,
  isGroup,
  leafForm,
  removeWord,
} from './condition-form';
import { problemOf } from './rule-form';

export interface AccountChoice {
  id: number;
  name: string;
}

// The tests of a rule: "all of", "any of" or "none of" these, each a test or a group of its own. It edits the reactive form
// it is given; the rule dialog reads the form's value when it saves.
@Component({
  selector: 'app-condition-group',
  imports: [ReactiveFormsModule, Dropdown],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './condition-group.scss',
  templateUrl: './condition-group.html',
})
export class ConditionGroup {
  readonly group = input.required<GroupForm>();
  readonly accounts = input<AccountChoice[]>([]);
  readonly level = input(1);
  // A nested group can be taken out; the first one is the rule's own.
  readonly removable = input(false);
  readonly remove = output<void>();

  protected readonly fields = FIELD_NAMES;
  protected readonly channels = CHANNELS;
  protected readonly directions = DIRECTIONS;
  protected readonly fieldLabel = FIELD_LABEL;
  protected readonly directionLabel = DIRECTION_LABEL;
  protected readonly opLabel = opLabel;
  protected readonly problem = problemOf;
  protected readonly maxLevel = MAX_GROUP_DEPTH;

  protected readonly isGroup = isGroup;
  protected readonly asGroup = (n: NodeForm) => n as GroupForm;
  protected readonly asLeaf = (n: NodeForm) => n as LeafForm;

  protected ops(leaf: LeafForm): string[] {
    return FIELDS[leaf.controls.field.value]?.ops ?? [];
  }

  protected kind(leaf: LeafForm): string {
    return FIELDS[leaf.controls.field.value]?.kind ?? 'text';
  }

  // How the value is asked for: a list of words, a tick for each choice, two ends, or one value.
  protected shape(leaf: LeafForm): 'words' | 'ticks' | 'between' | 'one' {
    const { field, op } = leaf.getRawValue();
    if (op === 'between') return 'between';
    if (takesList(field, op))
      return takesWords(field, op) || this.kind(leaf) === 'paise' || this.kind(leaf) === 'date'
        ? 'words'
        : 'ticks';
    return 'one';
  }

  protected choices(leaf: LeafForm): { value: string; label: string }[] {
    const kind = this.kind(leaf);
    if (kind === 'direction')
      return DIRECTIONS.map((v) => ({ value: v, label: DIRECTION_LABEL[v] }));
    if (kind === 'channel') return CHANNELS.map((v) => ({ value: v, label: v }));
    return this.accounts().map((a) => ({ value: String(a.id), label: a.name }));
  }

  protected setField(leaf: LeafForm, event: Event) {
    changeField(leaf, (event.target as HTMLSelectElement).value);
  }

  protected setOp(leaf: LeafForm, event: Event) {
    changeOp(leaf, (event.target as HTMLSelectElement).value);
  }

  protected add(leaf: LeafForm, box: HTMLInputElement, event?: Event) {
    event?.preventDefault();
    addWord(leaf, box.value);
    box.value = '';
  }

  protected drop(leaf: LeafForm, index: number) {
    removeWord(leaf, index);
  }

  protected ticked(leaf: LeafForm, value: string): boolean {
    return leaf.controls.values.value.includes(value);
  }

  protected tick(leaf: LeafForm, value: string, on: boolean) {
    const rest = leaf.controls.values.value.filter((v) => v !== value);
    leaf.controls.values.setValue(on ? [...rest, value] : rest);
    leaf.controls.values.markAsDirty();
  }

  protected addTest() {
    this.group().controls.children.push(leafForm(emptyLeaf()));
    this.group().markAsDirty();
  }

  protected addGroup() {
    this.group().controls.children.push(groupForm({ ...emptyGroup(), mode: 'any' }));
    this.group().markAsDirty();
  }

  protected removeChild(child: NodeForm) {
    const list = this.group().controls.children;
    list.removeAt(list.controls.indexOf(child));
    this.group().markAsDirty();
  }

  protected shown(c: { touched: boolean; dirty: boolean }): boolean {
    return c.touched || c.dirty;
  }
}
