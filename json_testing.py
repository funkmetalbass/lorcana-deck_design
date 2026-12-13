import json

# Open the file and load the data
with open('./master_cardlist.json', 'r', encoding='utf-8') as file:
    data = json.load(file)

with open('./my_decks/emruby_pool.txt', 'r', encoding='utf-8') as file:
    for x in file:
        d=data.get(x[2:-1],None)
        if d:
            it=d["InkType"]
            print(it,"  ",x[2:])
    
# 'data' is now a standard Python dictionary or list
#print(data.keys())
