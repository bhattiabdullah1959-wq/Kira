---
name: kira-lists
description: Add, tick off, read and clear the shopping and to-do lists
version: 1.0.0
metadata:
  hermes:
    tags: [homeassistant, todo, shopping, lists, kira]
    category: home
---

# KIRA lists

## When to Use

Add X to my list, put X on the shopping list, what's on the list, tick off X,
clear the shopping list, do we need milk.

## Procedure

1. **Choose the list.** Two Home Assistant `todo` entities:
   - `todo.shopping_list` — food and household (ships with Home Assistant)
   - `todo.kira_todo` — everything else. It is the **Local To-do** integration
     named "Kira Todo"; `docs/home-assistant.md` step 2 explains how to add it.
   Call `ha_list_entities(domain="todo")` first. If `todo.kira_todo` is not
   there, use the list that exists and say which one you used; never invent
   an entity id. If the household says "my list" without naming it, shopping
   wins for food words, otherwise use `todo.kira_todo` and say which one you
   used.
2. **Add.** `ha_call_service(domain="todo", service="add_item",
   entity_id="todo.shopping_list", data={"item": "milk"})`
   Keep the item short and lower-case-ish: "milk", "batteries AA", not
   "I need to buy some milk tomorrow".
3. **Read.** `ha_call_service(domain="todo", service="get_items",
   entity_id="todo.shopping_list", data={"status": "needs_action"})`
   Read at most six items aloud, then say how many more there are. Never read
   thirty items.
4. **Tick off.** `ha_call_service(domain="todo", service="update_item",
   entity_id="todo.shopping_list", data={"item": "milk", "status": "completed"})`
   Match loosely — "the milk" finds "milk". If two items match, ask which.
5. **Clear.** `ha_call_service(domain="todo", service="remove_item",
   entity_id="todo.shopping_list", data={"item": "..."})` per item, or
   `todo.remove_completed_items` for the completed ones. Clearing the whole list
   needs an explicit yes.
6. **Answer the question form.** "Do we need milk?" is a read, not an add. Check
   `needs_action` items for a match and answer yes or no.

## Pitfalls

- **Duplicates.** Check the list before adding if the item is vague ("bread").
  Say "already on the list" rather than adding it twice.
- **`get_items` returns a response object.** It comes back as a service response,
  not a state change; if the tool shows nothing useful, fall back to reading
  `todo.shopping_list` attributes (`items`) via `ha_get_state`.
- **Do not spell out the list** character by character or read the JSON.
- **Quantities.** "Two kilos of potatoes" becomes item "potatoes" and the size is
  spoken back once: "Potatoes, two kilos."
- **Clearing is destructive to the household's work.** Always confirm.

## Verification

After an add, `ha_get_state("todo.shopping_list")` and check the item count went
up by one. After a tick-off, check it moved to `completed`. If the count did not
change, the item text probably did not match — say so.
